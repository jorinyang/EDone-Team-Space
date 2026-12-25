"""HTTPS destinations for administrator-configured model APIs."""
from __future__ import annotations

import asyncio
from ipaddress import ip_address
import re
import socket
from urllib.parse import urlsplit

import httpx

from .core import Problem, require

_ENDPOINTS = {"models": "GET", "chat/completions": "POST", "messages": "POST", "responses": "POST"}
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_INVALID = "请填写有效的公网 HTTPS Base URL，不含账号、参数或片段"
_PUBLIC = "模型服务只允许使用公网地址"


def _public(address):
    # Exclude multicast, special-use and transition ranges across Python versions.
    return (address.is_global and not address.is_multicast and not address.is_reserved
            and (address.version == 4 or (address.sixtofour is None and address.teredo is None)))


def normalize(base_url: str) -> str:
    """Validate without I/O. Only an empty API path implies /v1."""
    value = base_url.strip(" ")
    require(re.fullmatch(r"[!-~]{1,1024}", value) and not set(value).intersection("@?#\\%"), _INVALID, 422)
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise Problem(422, _INVALID) from None
    require(parts.scheme == "https" and host and port != 0
            and re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?", parts.netloc),
            _INVALID, 422)
    try:
        address = ip_address(host)
    except ValueError:
        labels = host.split(".")
        require(1 < len(labels) and len(host) <= 253 and all(_LABEL.fullmatch(v) for v in labels)
                and labels[-1][0].isalpha(), _INVALID, 422)
        require(not host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")), _PUBLIC, 422)
    else:
        require(_public(address), _PUBLIC, 422)
        host = str(address) if address.version == 4 else f"[{address}]"
    path = parts.path.rstrip("/") or "/v1"
    require(re.fullmatch(r"/[a-zA-Z0-9._~+/-]+", path) and "//" not in path
            and not {".", ".."}.intersection(path.split("/")), _INVALID, 422)
    require(not any(path.lower().endswith("/" + name) for name in _ENDPOINTS),
            "请填写 Base URL，去掉末尾的具体接口路径", 422)
    return "https://" + host + (f":{port}" if port and port != 443 else "") + path


async def _resolve(host, port):
    records = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [record[4][0] for record in records]


async def build_request(client: httpx.AsyncClient, method: str, base_url: str, endpoint: str, *,
                        headers: dict, content: bytes | None = None, timeout: float | None = None) -> httpx.Request:
    """Use a fresh client per call without redirects or environment proxies."""
    require(_ENDPOINTS.get(endpoint) == method, "不支持的模型接口", 422)
    url = httpx.URL(normalize(base_url) + "/" + endpoint)
    host = url.raw_host.decode("ascii")
    try:
        async with asyncio.timeout(5):
            addresses = [ip_address(ip) for ip in await _resolve(host, url.port or 443)]
    except TimeoutError:
        raise Problem(502, "解析模型服务地址超时，请稍后重试") from None
    except (OSError, ValueError):
        raise Problem(502, "无法解析模型服务地址，请检查 Base URL") from None
    require(addresses, "模型服务地址没有解析结果", 502)
    require(all(_public(ip) for ip in addresses), _PUBLIC, 422)
    # Pin the socket destination to a validated address. Preserve the original
    # authority for both HTTP virtual hosting and TLS certificate validation.
    destination = min(addresses, key=lambda ip: ip.version)
    try:
        request = client.build_request(method, url.copy_with(host=str(destination)),
                                       headers=headers, content=content,
                                       timeout=client.timeout if timeout is None else timeout,
                                       extensions={"sni_hostname": host})
        request.headers["Host"] = url.netloc.decode("ascii")
        return request
    except (httpx.InvalidURL, ValueError):
        raise Problem(422, "请检查模型服务地址和 API Key 格式") from None
