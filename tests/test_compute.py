"""Offline EDone access, protocol, spending, error and isolation tests."""
import asyncio
import concurrent.futures
from datetime import datetime, timezone
import json
import time

import httpx
import pytest

from server import access, auth, core as C, compute_budget as B, compute_gateway as G
from test_access import browser, client

MODEL = "test-model"
CHANNEL = "test-gateway-secret-never-disclose"
ENTRY = dict(id=MODEL, provider="deepseek", channel="private", title="课堂专用",
             enabled=True, revision=0, max_output=4096,
             custom_price=dict(input="100",read="10",write="100",long_write="100",output="100"))
BODY = dict(model=MODEL,messages=[{"role":"user","content":"only-in-memory"}],max_tokens=30)
USAGE = {"prompt_tokens":12, "completion_tokens":5, "total_tokens":17}


def set_policy(b, db, scope, **kwargs):
    policy = B.policy(db, scope)
    res = b.post("/api/compute/admin/policy", json={**policy,**kwargs})
    assert res.status_code == 200, res.text
    return res.json()


def grant(b, member, models=None):
    return set_policy(b, member.db,member.uid,enabled=True,apps=list(B.APPS),models=models or [MODEL])


def provision(admin, member):
    b = browser(admin, "work")
    assert b.post("/api/compute/admin/model",json=ENTRY).status_code == 200
    set_policy(b,admin.db,"team",enabled=True)
    set_policy(b,admin.db,"courses",enabled=True,models=[MODEL])
    grant(b,member)
    return b, browser(member, "work")


def issue(b, models=None):
    r = b.post("/api/compute/keys",json=dict(label="电脑",models=models or [MODEL],days=7))
    assert r.status_code == 200, r.text
    data = r.json()
    return data["id"], {"Authorization":"Bearer "+data["secret"]}


@pytest.fixture
def mock_gateway(monkeypatch, tmp_path):
    cfg=tmp_path/"gateway.json"
    cfg.write_text(json.dumps({"origin":"http://127.0.0.1:19234","channels":{"private":CHANNEL}}))
    cfg.chmod(0o600)
    monkeypatch.setenv("EDONE_SUB2API_CONFIG",str(cfg))
    calls = []

    def handle(request):
        assert request.url.host == "127.0.0.1" and request.url.port==19234
        assert request.headers["Authorization"] == "Bearer "+CHANNEL
        assert "cookie" not in request.headers and "x-edone-teacher" not in request.headers
        calls.append(request)
        if request.method == "GET":
            return httpx.Response(200,json={"data":[{"id":MODEL},{"id":"../illegal"}]})
        payload=json.loads(request.content)
        if payload.get("stream"):
            chunks=[dict(choices=[dict(delta={"content":"83"})]),dict(choices=[],usage=USAGE)]
            text="".join("data: "+json.dumps(x)+"\n\n" for x in chunks)
            if payload.get("temperature")!=0.1:
                text+="data: [DONE]\n\n"
            return httpx.Response(200,text=text,headers={"Content-Type":"text/event-stream"})
        if payload.get("temperature")==0.09:
            return httpx.Response(429,text=CHANNEL)
        if payload.get("temperature")==0.11:
            return httpx.Response(200,json={"choices":[]})
        if payload.get("temperature")==0.12:
            raise httpx.ReadTimeout("slow")
        if "演示无效分数" in request.content.decode():
            return httpx.Response(200,json={"choices":[{"message":{"content":"75/100"}}],"usage":USAGE})
        if "演示无最终答案" in request.content.decode():
            return httpx.Response(200,json={"choices":[{"message":{"content":"","reasoning_content":"93"}}],
                                                 "usage":USAGE})
        reply="判断|课堂测试|对" if "出题助手" in request.content.decode() else "83"
        return httpx.Response(200,json={"choices":[{"message":{"content":reply}}],"usage":USAGE})
    monkeypatch.setattr(G,"client",lambda:httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    return calls


def test_roles_config_csrf_and_scoped_credentials(users, mock_gateway):
    admin,member,other=users
    b,m=provision(admin,member)
    api=client("api")
    assert m.get("/api/compute/admin").status_code==403
    assert m.post("/api/compute/admin/model",json=ENTRY).status_code==403
    assert b.post("/api/compute/admin/model",json=ENTRY).status_code==409
    assert b.post("/api/compute/admin/catalog",json={"channel":"private"}).json()["models"]==[MODEL]
    assert b.post("/api/compute/admin/policy",json=B.policy(admin.db,"team"),headers={"Origin":"https://bad.invalid"}).status_code==403
    assert browser(admin,"kb").get("/api/compute").status_code==404
    assert client("work").get("/api/compute").status_code==401
    assert browser(other,"work").post("/api/compute/keys",json={"label":"x","days":1,"models":[MODEL]}).status_code==403
    assert m.post("/api/compute/keys",json={"label":"x","days":1,"models":["not-granted"]}).status_code==403
    kid,h=issue(m)
    sec=h["Authorization"].split()[-1]
    assert sec not in m.get("/api/compute").text
    assert not any(x in b.get("/api/compute/admin").text for x in (sec,CHANNEL))
    assert other.uid not in m.get("/api/compute").text
    assert client("work").get("/v1/models",headers=h).status_code==404
    assert api.get("/v1/models").status_code==401
    assert api.get("/v1/models",headers={"Authorization":"Bearer ed_example_mcp"}).status_code==401
    assert api.get("/v1/models",headers={**h,"x-api-key":sec}).status_code==401
    assert api.get("/v1/models",headers=h).json()["data"][0]["id"]==MODEL
    assert api.get("/v1/models",headers={"x-api-key":sec}).status_code==200
    assert api.post("/api/tools/session.list",headers=h,json={}).status_code==401
    assert api.post("/v1/chat/completions",headers=h,json={**BODY,"model":"unauthorized"}).status_code==403
    assert browser(other,"work").post("/api/compute/revoke",json={"id":kid}).status_code==403
    assert b.post("/api/compute/revoke",json={"id":kid}).status_code==200
    assert api.get("/v1/models",headers=h).status_code==401
    assert len(mock_gateway)==1


def test_all_endpoints_usage_no_body_persistence(users,mock_gateway):
    admin,member,other=users
    b,m=provision(admin,member)
    api=client("api")
    kid,h=issue(m)
    r=m.post("/api/compute/play",json={"model":MODEL,"text":"brief chat"})
    assert r.status_code==200 and r.json()["choices"][0]["message"]["content"]=="83"
    assert api.post("/v1/chat/completions",headers=h,json=BODY).status_code==200
    r=api.post("/v1/chat/completions",headers=h,json={**BODY,"stream":True})
    assert r.status_code==200 and "[DONE]" in r.text
    assert json.loads(mock_gateway[-1].content)["stream_options"]["include_usage"]
    assert api.post("/v1/messages",headers=h,json=BODY).status_code==200
    assert api.post("/v1/responses",headers=h,json=dict(input="test",model=MODEL,store=True)).status_code==200
    assert json.loads(mock_gateway[-1].content)["store"] is False
    assert mock_gateway[-1].url.path=="/v1/responses"
    report=m.get("/api/compute").json()["report"]
    assert report["used"]["month_tokens"]==5*17 and report["used"]["parallel"]==0
    assert report["week"][-1]["requests"]==5
    assert report["recent"][0]["uid"]==member.uid
    assert b.get("/api/compute/admin").json()["report"]["used"]["day_tokens"]==85
    assert browser(other,"work").get("/api/compute").json()["report"]["recent"]==[]
    saved="\n".join(admin.db.iterdump())
    assert "only-in-memory" not in saved and CHANNEL not in saved and h["Authorization"].split()[-1] not in saved
    assert "brief chat" not in saved


def test_lifecycle_grants_and_suspension(users,mock_gateway):
    admin,member,_=users
    b,m=provision(admin,member)
    api=client("api")
    _,h=issue(m)
    access.manage(admin,member.uid,access.SetUser(role="member",active=True,grants={"compute.use":False}))
    assert m.get("/api/compute").status_code==403
    assert api.get("/v1/models",headers=h).status_code==401
    access.manage(admin,member.uid,access.SetUser(role="member",active=True,grants={}))
    assert api.get("/v1/models",headers=h).status_code==401
    _,h=issue(m)
    set_policy(b,admin.db,member.uid,enabled=False)
    grant(b,member)
    assert api.get("/v1/models",headers=h).status_code==401
    _,h=issue(m)
    access.manage(admin,member.uid,access.SetUser(role="member",active=False,grants={}))
    assert api.post("/v1/chat/completions",headers=h,json=BODY).status_code==401
    assert m.get("/api/compute").status_code==401
    assert not mock_gateway


def test_removed_model_never_rebound_to_personal_key(users,mock_gateway):
    admin,member,_=users
    b,m=provision(admin,member)
    assert b.post("/api/compute/admin/model",json={**ENTRY,"id":"other"}).status_code==200
    granted=[MODEL,"other"]
    grant(b,member,granted)
    api=client("api")
    kid,h=issue(m,granted)
    grant(b,member,["other"])
    grant(b,member,granted)
    assert [x["id"] for x in api.get("/v1/models",headers=h).json()["data"]]==["other"]
    assert api.post("/v1/chat/completions",headers=h,json=BODY).status_code==403
    C.update(admin.db,"compute_keys",kid,{"expires":C.now()-1})
    assert api.get("/v1/models",headers=h).status_code==401


def test_team_app_person_reservations_and_limits(users,mock_gateway):
    admin,member,other=users
    b,m=provision(admin,member)
    api=client("api")
    _,h=issue(m)
    _,h2=issue(m)
    grant(b,other)
    _,h3=issue(browser(other,"work"))
    set_policy(b,admin.db,member.uid,day_requests=1)
    assert api.post("/v1/chat/completions",headers=h,json=BODY).status_code==200
    assert api.post("/v1/chat/completions",headers=h2,json=BODY).status_code==429
    assert m.post("/api/compute/play",json={"text":"trial","model":MODEL}).status_code==429
    set_policy(b,admin.db,"client",day_requests=1)
    assert api.post("/v1/chat/completions",headers=h3,json=BODY).status_code==429
    set_policy(b,admin.db,"client",day_requests=0)
    assert api.post("/v1/chat/completions",headers=h3,json=BODY).status_code==200
    set_policy(b,admin.db,"team",day_requests=2)
    assert api.post("/v1/chat/completions",headers=h3,json=BODY).status_code==429
    assert len(mock_gateway)==2
    set_policy(b,admin.db,"team",day_requests=0)
    for field in ("day_fen","week_fen","month_fen"):
        set_policy(b,admin.db,other.uid,**{field:1})
        assert api.post("/v1/chat/completions",headers=h3,json=BODY).status_code==429
        set_policy(b,admin.db,other.uid,**{field:0})
    set_policy(b,admin.db,"team",rpm=1)
    assert api.post("/v1/chat/completions",headers=h3,json=BODY).status_code==429
    set_policy(b,admin.db,"team",enabled=False)
    assert api.get("/v1/models",headers=h3).status_code==403


def test_atomic_concurrency_and_recovery(users,mock_gateway):
    admin,member,_=users
    b,_=provision(admin,member)
    set_policy(b,admin.db,member.uid,parallel=1)
    def attempt(i):
        with C.connection() as db:
            try:
                return B.reserve(C.Context(db,member.user),"center",MODEL,40,30,512)[0]
            except C.Problem as exc:
                assert exc.status==429
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results=[v for v in pool.map(attempt,range(10)) if v]
    assert len(results)==1
    assert B.totals(admin.db,"team",C.now())["month_tokens"]==70
    B.finish(results[0],time.monotonic(),"ok",200,(6,7))
    B.finish(results[0],time.monotonic(),"failed",500)
    assert B.totals(admin.db,"team",C.now())["month_tokens"]==13
    rid=attempt(0)
    B.expire(admin.db,C.now()+B.LEASE+1)
    assert C.one(admin.db,"SELECT state,estimated FROM compute_calls WHERE id=?",(rid,))=={"state":"interrupted","estimated":1}
    assert attempt(1)


def test_only_supported_parameters_and_graceful_interruptions(users,mock_gateway):
    admin,member,_=users
    b,m=provision(admin,member)
    api=client("api")
    _,h=issue(m)
    for changes in ({"n":3},{"stream":"true"},{"max_tokens":-1},{"max_tokens":4097},
                    {"previous_response_id":"other"},{"tools":[{"type":"web_search"}]},
                    {"messages":[{"role":"user","content":[{"type":"input_image","image_url":"abc"}]}]}):
        assert api.post("/v1/chat/completions",headers=h,json={**BODY,**changes}).status_code==400
    assert not mock_gateway
    def run(temp,stream=False):
        return api.post("/v1/chat/completions",headers=h,json={**BODY,"temperature":temp,"stream":stream})
    r=run(0.09)
    assert r.status_code==429 and CHANNEL not in r.text and "error" in r.json()
    assert B.totals(admin.db,member.uid,C.now())["month_tokens"]==0
    assert run(0.11).status_code==200
    assert run(0.12).status_code==502
    assert "event: error" in run(0.1,True).text
    report=m.get("/api/compute").json()["report"]
    assert report["used"]["parallel"]==0 and len([x for x in report["recent"] if x["estimated"]])==3


def test_shanghai_calendar_month_and_cache_usage():
    t=int(datetime(2026,11,30,16,0,tzinfo=timezone.utc).timestamp())
    assert B.windows(t)==(t,t-86400,t)
    assert B.windows(t-1)[2]<t-86400
    u=G.Usage()
    u.add({"message":{"usage":{"input_tokens":12,"cache_read_input_tokens":8,
                                 "cache_creation_input_tokens":4,"output_tokens":1}}})
    u.add({"usage":{"output_tokens":8}})
    assert u.result()==(24,8,8,4,0)


def test_team_cap_is_shared_across_members_and_tools(users,mock_gateway):
    admin,member,other=users
    b,_=provision(admin,member)
    grant(b,other)
    set_policy(b,admin.db,"team",day_fen=1)
    def attempt(i):
        person=member if i%2 else other
        with C.connection() as db:
            try:
                return B.reserve(C.Context(db,person.user),"center" if i%2 else "courses",
                                 MODEL,40,30,512)[0]
            except C.Problem as e:
                assert e.status==429 and "全团队" in e.detail
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        accepted=[s for s in pool.map(attempt,range(12)) if s]
    assert len(accepted)==1
    B.finish(accepted[0],time.monotonic(),"ok",200,(10,5))
    assert attempt(1)
    assert B.totals(admin.db,"team",C.now())["day_tokens"]==85


@pytest.mark.parametrize("disconnect_at",[1,2])
def test_stream_close_before_first_or_during_body(users,mock_gateway,disconnect_at):
    admin,member,_=users
    provision(admin,member)
    rid,entry,_=B.reserve(member,"center",MODEL,40,30,512)
    async def run():
        from starlette.requests import ClientDisconnect
        delivery=G.Delivery(rid)
        reply=await delivery.deliver(entry,G.CHAT,{**BODY,"stream":True})
        sent=[]
        async def lost(message):
            sent.append(message["type"])
            if len(sent)==disconnect_at:
                raise OSError("client disconnected")
        async def receive():
            return {"type":"http.disconnect"}
        with pytest.raises((ClientDisconnect,OSError)):
            await reply({"type":"http","asgi":{"spec_version":"2.4"}},receive,lost)
        assert delivery.closed and delivery.http.is_closed and delivery.reply.is_closed
    asyncio.run(run())
    row=C.one(admin.db,"SELECT state,estimated,units FROM compute_calls WHERE id=?",(rid,))
    assert row=={"state":"interrupted","estimated":1,"units":70}
    assert B.totals(admin.db,"team",C.now())["parallel"]==0


def test_text_only_stateless_content_and_schema():
    for endpoint,blocked in [
        (G.CHAT,dict(messages=[{"role":"user","content":[{"type":"video_url","video_url":"x"}]}])),
        (G.CHAT,dict(messages=BODY["messages"],extra_body={"service_tier":"auto"})),
        ("messages",dict(messages=BODY["messages"],system=[{"type":"document"}])),
        ("responses",dict(input=[{"type":"item_reference","id":"x"}])),
        ("responses",dict(input="text",conversation="other")),
    ]:
        with pytest.raises(C.Problem) as error:
            G.validate(dict(model=MODEL,**blocked),endpoint,"a")
        assert error.value.status==400
    sample=dict(model=MODEL,messages=BODY["messages"],tools=[{"type":"function","function":{
        "name":"classify","parameters":{"type":"object","properties":{"file_id":{"type":"string"}}}}}],
        prompt_cache_key="supplied",metadata={"user_id":"supplied"},user="supplied")
    G.validate(sample,G.CHAT,"a")
    assert "supplied" not in C.dump(sample) and sample["prompt_cache_key"].startswith("edone_")
    message=dict(model=MODEL,messages=[{"role":"assistant","content":[
        {"type":"tool_use","name":"classify","input":{"type":"custom"}}]}])
    G.validate(message,"messages","a")


def test_pilot_requires_designated_admin_and_empty_center(users,monkeypatch):
    from deployment.compute_pilot import initialize
    admin,member,other=users
    model=B.ModelEntry(**ENTRY)
    with pytest.raises(C.Problem):
        initialize(admin.db,model)
    assert not C.scalar(admin.db,"SELECT COUNT(*) FROM compute_models")
    monkeypatch.setenv("DING_ADMIN",admin.user["ding"])
    initialize(admin.db,model)
    assert B.policy(admin.db,"team")["month_fen"]==350
    assert B.policy(admin.db,"courses")["models"]==[MODEL]
    for tool in B.APPS:
        assert B.access(admin,tool)[1]=={MODEL}
        for u in (member,other):
            with pytest.raises(C.Problem):
                B.access(u,tool)
    assert C.scalar(admin.db,"SELECT COUNT(*) FROM audit WHERE channel='deployment' AND uid IS NULL")==6
    assert not C.scalar(admin.db,"SELECT COUNT(*) FROM compute_keys")
    assert not C.scalar(admin.db,"SELECT COUNT(*) FROM logins")
    with pytest.raises(C.Problem):
        initialize(admin.db,model)


def test_no_config_safe_offline_state(users,tmp_path,monkeypatch):
    monkeypatch.delenv("EDONE_SUB2API_CONFIG",raising=False)
    b=browser(users[0],"work")
    assert b.get("/api/compute/admin").json()["channels"]==[]
    assert b.post("/api/compute/admin/model",json=ENTRY).status_code==503
    assert b.post("/api/compute/play",json={"text":"no","model":MODEL}).status_code==403
    config=tmp_path/"gw"
    config.write_text(json.dumps({"origin":"http://example.org","channels":{}}))
    config.chmod(0o600)
    monkeypatch.setenv("EDONE_SUB2API_CONFIG",str(config))
    with pytest.raises(C.Problem):
        G.settings()
