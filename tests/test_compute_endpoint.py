"""Direct model endpoints. Only simulated resolution and in-memory requests."""
import asyncio
import socket

import httpx
import pytest

from server import compute_endpoint as endpoint
from server.core import Problem

HOST = "api.example.invalid"
BASE = f"https://{HOST}"
IPV4 = "93.184.216.34"
IPV6 = "2606:4700:4700::1111"


def test_normalize_api_root_and_custom_paths():
    assert endpoint.normalize(" HTTPS://API.Example.Invalid:443/ ") == BASE + "/v1"
    for path in ("/v1", "/compatible-mode/v1", "/v1beta/openai", "/custom_1.2/API"):
        assert endpoint.normalize(BASE + ":8443" + path + "/") == BASE + ":8443" + path
    assert endpoint.normalize(f"https://[{IPV6}]") == f"https://[{IPV6}]/v1"
    assert endpoint.normalize(f"https://{IPV4}") == f"https://{IPV4}/v1"


@pytest.mark.parametrize("value", [
    "", "http://example.invalid", "https://", "https://localhost", "https://test.local",
    "https://127.0.0.1", "https://10.2.3.4", "https://[::1]", "https://[fc00::1]",
    "https://dummy:example@api.example.invalid", BASE + ":0", BASE + ":70000",
    BASE + "/v1?token=example", BASE + "#example", BASE + "/../v1", BASE + "/api\\v1",
    BASE + "/v1/models/", BASE + "/v1/chat/completions", BASE + "/messages", BASE + "/responses",
])
def test_invalid_base_is_rejected_without_disclosing_input(value):
    with pytest.raises(Problem) as caught:
        endpoint.normalize(value)
    assert caught.value.status == 422
    assert "example" not in caught.value.detail


def test_validated_destination_and_tls_authority(monkeypatch):
    lookups = []

    async def check():
        async def resolve(host, port, *, type):
            lookups.append((host, port, type))
            answers = [(socket.AF_INET6, type, 6, "", (IPV6, port, 0, 0))]
            if port == 8443:
                answers.append((socket.AF_INET, type, 6, "", (IPV4, port)))
            return answers

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
        async with httpx.AsyncClient(trust_env=False, timeout=40) as client:
            req = await endpoint.build_request(client, "GET", BASE, "models", headers={}, timeout=12)
            assert str(req.url) == f"https://[{IPV6}]/v1/models"
            assert req.headers["Host"] == req.extensions["sni_hostname"] == HOST
            assert req.extensions["timeout"]["read"] == 12
        for action in ("chat/completions", "messages", "responses"):
            async with httpx.AsyncClient(trust_env=False, timeout=40) as client:
                req = await endpoint.build_request(client, "POST", BASE + ":8443/provider/v1/", action,
                                                   headers={"Content-Type": "application/json"}, content=b"{}")
                assert str(req.url) == f"https://{IPV4}:8443/provider/v1/{action}"
                assert req.headers["Host"] == HOST + ":8443"
                assert req.extensions["sni_hostname"] == HOST
                assert req.extensions["timeout"]["read"] == 40
                assert req.headers["Content-Type"] == "application/json" and req.content == b"{}"

    asyncio.run(check())
    assert lookups == [(HOST, port, socket.SOCK_STREAM) for port in (443, 8443, 8443, 8443)]


def test_unavailable_destinations_and_unsupported_calls(monkeypatch):
    answers = iter([[IPV4, "192.168.1.12"], ["169.254.1.2"], [], None])

    async def resolve(host, port):
        answer = next(answers)
        if answer is None:
            raise socket.gaierror("synthetic resolver failure")
        return answer

    async def check():
        async with httpx.AsyncClient(trust_env=False) as client:
            for method, action in (("GET", "responses"), ("POST", "models"), ("POST", "anything")):
                with pytest.raises(Problem, match="接口"):
                    await endpoint.build_request(client, method, BASE, action, headers={})
            for code in (422, 422, 502, 502):
                with pytest.raises(Problem) as caught:
                    await endpoint.build_request(client, "GET", BASE, "models", headers={})
                assert caught.value.status == code
                assert HOST not in caught.value.detail and "synthetic" not in caught.value.detail

    monkeypatch.setattr(endpoint, "_resolve", resolve)
    asyncio.run(check())
