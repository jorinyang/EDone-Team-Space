"""Offline API and billing tests for direct providers. No DNS or model traffic."""
import asyncio
import json

import httpx
import pytest

from server import compute_budget, compute_endpoint, compute_gateway, core as C
from test_access import browser, client
from test_compute import BODY, CHANNEL, ENTRY, MODEL, USAGE, grant, issue, mock_gateway, set_policy

ADMIN = "/api/compute/admin"
SAVE = ADMIN + "/direct-model"
CATALOG = ADMIN + "/direct-catalog"
URL = "https://models.example.test"
SECRET = "synthetic-provider-credential"
REPLACEMENT = "replacement-provider-credential"
SOURCE = dict(provider="openai", base_url=URL, api_key=SECRET)
DIRECT = {k: v for k, v in ENTRY.items() if k != "channel"} | SOURCE
SAVED = dict(provider="openai", base_url=URL + "/v1", id=MODEL, revision=1)


@pytest.fixture
def synthetic_dns(monkeypatch):
    async def resolve(host, port):
        assert (host, port) == ("models.example.test", 443)
        return ["93.184.216.34"]

    monkeypatch.setattr(compute_endpoint, "_resolve", resolve)


@pytest.fixture
def provider(monkeypatch, synthetic_dns):
    monkeypatch.delenv("EDONE_SUB2API_CONFIG", raising=False)
    calls = []

    def handle(request):
        assert request.url.scheme == "https" and request.url.host == "93.184.216.34"
        assert request.headers["host"] == request.extensions["sni_hostname"] == "models.example.test"
        assert not {"cookie", "x-edone-csrf", "x-edone-teacher"} & request.headers.keys()
        calls.append(request)
        if request.method == "GET":
            assert not request.content
            if request.headers["authorization"] == "Bearer " + REPLACEMENT:
                return httpx.Response(401, text=REPLACEMENT)
            return httpx.Response(200, json={"data": [{"id": MODEL}, {"id": MODEL}, {"id": "../bad"},
                                                     {"id": SECRET}]})
        body = json.loads(request.content)
        assert body["model"] == MODEL
        if body.get("stream"):
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text='data: ' + json.dumps({"usage": USAGE}) + '\n\ndata: [DONE]\n\n')
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": USAGE})

    monkeypatch.setattr(compute_gateway, "client",
                        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    return calls


def test_catalog_and_save_are_admin_only_and_never_return_keys(users, provider):
    admin, member, _ = users
    b, m = browser(admin, "work"), browser(member, "work")
    for route, data in ((CATALOG, SOURCE), (SAVE, DIRECT)):
        assert m.post(route, json=data).status_code == 403
        assert b.post(route, json=data, headers={"Origin": "https://other.invalid"}).status_code == 403
        invalid = b.post(route, json=data | {"base_url": URL + "?key=" + SECRET})
        assert invalid.status_code == 422 and SECRET not in invalid.text
    assert not provider
    assert b.post(CATALOG, json=SOURCE).json() == {"models": [MODEL]}
    assert provider[0].url.path == "/v1/models"
    assert provider[0].headers["authorization"] == "Bearer " + SECRET
    assert not C.scalar(admin.db, "SELECT count(*) FROM compute_calls")
    assert not b.get(ADMIN).json()["models"]
    rejected = b.post(CATALOG, json=SOURCE | {"api_key": REPLACEMENT})
    assert rejected.status_code == 502 and REPLACEMENT not in rejected.text
    assert b.post(SAVE, json=DIRECT).json() == {"id": MODEL, "revision": 1}
    assert len(provider) == 2
    summary = b.get(ADMIN)
    row, = summary.json()["models"]
    assert row["ready"] and row["direct"] == {"base_url": URL + "/v1"}
    assert SECRET.encode() not in C.scalar(admin.db, "SELECT sealed_key FROM compute_direct")
    assert SECRET not in summary.text and SECRET not in "\n".join(admin.db.iterdump())


def test_direct_web_and_personal_clients_share_budget_without_gateway(users, provider):
    admin, member, _ = users
    b, m = browser(admin, "work"), browser(member, "work")
    assert b.post(SAVE, json=DIRECT | {"base_url": URL + "/compatible/v2/"}).status_code == 200
    set_policy(b, admin.db, "team", enabled=True)
    trial = {"model": MODEL, "text": "synthetic trial"}
    assert m.post("/api/compute/play", json=trial).status_code == 403
    grant(b, member)
    info = m.get("/api/compute")
    assert info.json()["models"]["center"][0]["id"] == MODEL
    assert URL not in info.text and SECRET not in info.text
    api = client("api")
    _, headers = issue(m)
    models = api.get("/v1/models", headers=headers)
    assert models.json()["data"][0]["id"] == MODEL
    assert URL not in models.text and SECRET not in models.text
    assert not provider
    assert m.post("/api/compute/play", json=trial).json()["choices"][0]["message"]["content"] == "ok"
    streamed = api.post("/v1/chat/completions", json=BODY | {"stream": True}, headers=headers)
    assert streamed.status_code == 200 and "[DONE]" in streamed.text
    set_policy(b, admin.db, member.uid, day_requests=2)
    assert api.post("/v1/chat/completions", json=BODY, headers=headers).status_code == 429
    assert len(provider) == 2
    for request in provider:
        assert request.url.path == "/compatible/v2/chat/completions"
        assert request.headers["authorization"] == "Bearer " + SECRET
    calls = C.rows(admin.db, "SELECT * FROM compute_calls")
    assert {c["app"] for c in calls} == {"center", "client"}
    assert all(c["uid"] == member.uid and c["state"] == "ok" and c["cost_nano"] == 1_700_000
               and c["units"] == 17 and c["gateway_nano"] is None for c in calls)
    assert SECRET not in "\n".join(admin.db.iterdump())


def test_reuse_is_bound_to_provider_url_and_revision(users, provider):
    admin, member, _ = users
    b = browser(admin, "work")
    no_key = {k: v for k, v in DIRECT.items() if k != "api_key"}
    assert b.post(SAVE, json=no_key).status_code == 422
    assert b.post(SAVE, json=DIRECT).status_code == 200
    for change in ({"provider": "other"}, {"base_url": URL + "/another/v1"}):
        assert b.post(CATALOG, json=SAVED | change).status_code == 422
        assert b.post(SAVE, json=no_key | SAVED | change).status_code == 422
    assert not provider
    assert b.post(CATALOG, json=SAVED).json()["models"] == [MODEL]
    assert provider[-1].headers["authorization"] == "Bearer " + SECRET
    assert b.post(SAVE, json=no_key | SAVED | {"title": "新版"}).json()["revision"] == 2
    assert b.post(CATALOG, json=SAVED).status_code == 409
    assert b.post(SAVE, json=DIRECT | SAVED | {"api_key": REPLACEMENT}).status_code == 409
    assert b.post(CATALOG, json=SAVED | {"revision": 2}).json()["models"] == [MODEL]
    assert provider[-1].headers["authorization"] == "Bearer " + SECRET
    set_policy(b, admin.db, "team", enabled=True)
    grant(b, member)
    pending, entry, _ = compute_budget.reserve(member, "center", MODEL, 10, 30, 512)
    rotated = DIRECT | {"api_key": REPLACEMENT, "revision": 2, "base_url": URL + "/next"}
    assert b.post(SAVE, json=rotated).json()["revision"] == 3
    # A pending request belongs to the old destination. Release its reservation.
    with pytest.raises(C.Problem) as changed:
        asyncio.run(compute_gateway.Delivery(pending).deliver(entry, compute_gateway.CHAT, BODY))
    assert changed.value.status == 409 and all(req.method == "GET" for req in provider)
    assert C.scalar(admin.db, "SELECT cost_nano FROM compute_calls WHERE id=?", (pending,)) == 0
    assert browser(member, "work").post("/api/compute/play", json={"model": MODEL, "text": "ok"}).is_success
    assert provider[-1].headers["authorization"] == "Bearer " + REPLACEMENT
    assert provider[-1].url.path == "/next/chat/completions"
    assert REPLACEMENT not in b.get(ADMIN).text and REPLACEMENT not in "\n".join(admin.db.iterdump())


@pytest.mark.parametrize("phase", ["dns", "deadline", "response"])
def test_direct_timeout_accounting_depends_on_dispatch(users, provider, monkeypatch, phase):
    admin, member, _ = users
    b = browser(admin, "work")
    assert b.post(SAVE, json=DIRECT).is_success
    set_policy(b, admin.db, "team", enabled=True)
    grant(b, member)

    async def lookup(host, port):
        if phase == "dns":
            raise TimeoutError
        await asyncio.Event().wait()  # the outer deadline expires before the DNS timer

    def delayed_reply(request):
        provider.append(request)
        raise httpx.ReadTimeout("no response", request=request)

    if phase == "response":
        monkeypatch.setattr(compute_gateway, "client",
                            lambda: httpx.AsyncClient(transport=httpx.MockTransport(delayed_reply)))
    else:
        monkeypatch.setattr(compute_endpoint, "_resolve", lookup)
        if phase == "deadline":
            monkeypatch.setattr(compute_gateway, "TOTAL_SECONDS", 0.1)
    reply = browser(member, "work").post("/api/compute/play", json={"model": MODEL, "text": "trial"})
    assert reply.status_code == 502
    call = C.one(admin.db, "SELECT state,units,estimated,cost_nano,reserved_nano FROM compute_calls")
    assert call["reserved_nano"] > 0
    if phase == "response":
        assert len(provider) == 1 and call["state"] == "interrupted" and call["estimated"]
        assert call["cost_nano"] == call["reserved_nano"] and call["units"] > 0
    else:
        assert not provider and call["state"] == "failed"
        assert call["cost_nano"] == call["units"] == call["estimated"] == 0
        assert ("解析模型服务地址超时" if phase == "dns" else "未发出") in reply.json()["error"]


def test_unknown_model_needs_price_to_enable(users, provider):
    admin, _, _ = users
    b = browser(admin, "work")
    unknown = DIRECT | {"custom_price": None}
    assert b.post(SAVE, json=unknown).status_code == 422
    assert not b.get(ADMIN).json()["models"]
    assert b.post(SAVE, json=unknown | {"enabled": False}).status_code == 200
    assert not b.get(ADMIN).json()["models"][0]["enabled"]
    assert not provider


def test_unexpected_credential_echo_is_not_forwarded(users, provider, monkeypatch):
    admin, member, _ = users
    b = browser(admin, "work")
    assert b.post(SAVE, json=DIRECT).is_success
    set_policy(b, admin.db, "team", enabled=True)
    grant(b, member)
    _, headers = issue(browser(member, "work"))

    def echo(request):
        result = {"choices": [{"message": {"content": "echo " + SECRET}}], "usage": USAGE}
        if json.loads(request.content).get("stream"):
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text="data: " + json.dumps(result) + "\n\ndata: [DONE]\n\n")
        return httpx.Response(200, json=result)

    monkeypatch.setattr(compute_gateway, "client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(echo)))
    api = client("api")
    response = api.post("/v1/chat/completions", json=BODY, headers=headers)
    assert response.status_code == 502 and SECRET not in response.text
    stream = api.post("/v1/chat/completions", json=BODY | {"stream": True}, headers=headers)
    assert "event: error" in stream.text and SECRET not in stream.text
    assert C.scalar(admin.db, "SELECT count(*) FROM compute_calls WHERE state='interrupted'") == 2


def test_missing_workspace_key_does_not_replace_it_or_save_partial_changes(users, provider, tmp_path):
    admin, member, _ = users
    b = browser(admin, "work")
    assert b.post(SAVE, json=DIRECT).status_code == 200
    set_policy(b, admin.db, "team", enabled=True)
    grant(b, member)
    original = tmp_path / "state" / "compute-direct.key"
    backup = original.rename(tmp_path / "retained.key")
    assert not b.get(ADMIN).json()["models"][0]["ready"]
    assert not browser(member, "work").get("/api/compute").json()["models"]["client"]
    assert b.post(CATALOG, json=SAVED).status_code == 503
    assert b.post(SAVE, json=DIRECT | {"id": "second"}).status_code == 503
    assert not original.exists() and not provider
    assert C.scalar(admin.db, "SELECT count(*) FROM compute_models") == 1
    backup.rename(original)
    assert b.post(CATALOG, json=SAVED).json()["models"] == [MODEL]


def test_switching_to_gateway_releases_direct_credentials(users, mock_gateway):
    admin, member, _ = users
    b = browser(admin, "work")
    assert b.post(ADMIN + "/model", json=ENTRY).status_code == 200
    assert b.post(SAVE, json=DIRECT | {"revision": 1}).status_code == 200
    assert b.get(ADMIN).json()["models"][0]["direct"]
    assert b.post(ADMIN + "/model", json=ENTRY | {"revision": 2}).status_code == 200
    assert not b.get(ADMIN).json()["models"][0].get("direct")
    assert not C.scalar(admin.db, "SELECT count(*) FROM compute_direct")
    assert b.post(CATALOG, json=SAVED | {"revision": 3}).status_code == 409
    set_policy(b, admin.db, "team", enabled=True)
    grant(b, member)
    assert browser(member, "work").post("/api/compute/play", json={"model": MODEL, "text": "ok"}).is_success
    assert len(mock_gateway) == 1 and mock_gateway[0].headers["authorization"] == "Bearer " + CHANNEL
