"""Text transport over Sub2API or an admin-configured provider connection."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import time

import anyio
import httpx
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from . import compute_budget as budget, compute_direct as direct, compute_endpoint as endpoint_url
from .compute_config import read_config
from .compute_pricing import Usage as Metered
from .core import Problem, digest, dump, require

MAX_INPUT = 2 * 1024 * 1024
MAX_REPLY = 16 * 1024 * 1024
MAX_LINE = 2 * 1024 * 1024
TOTAL_SECONDS = 155
CHAT = "chat/completions"
ENDPOINTS = (CHAT, "messages", "responses")
# Explicit options for stateless text inference. In particular a future
# upstream feature cannot silently grant shared server-side tools or storage.
COMMON = frozenset((
    "model", "stream", "temperature", "top_p", "tools", "tool_choice", "metadata",
    "user", "user_id", "safety_identifier", "prompt_cache_key", "prompt_cache_retention",
))
FIELDS = {
    CHAT: COMMON | {"messages", "max_tokens", "max_completion_tokens", "store", "stream_options",
        "n", "stop", "frequency_penalty", "presence_penalty", "seed", "logprobs", "top_logprobs",
        "logit_bias", "response_format", "reasoning_effort", "reasoning", "thinking", "verbosity",
        "parallel_tool_calls", "functions", "function_call", "enable_thinking", "thinking_budget",
        "top_k", "min_p", "repetition_penalty"},
    "messages": COMMON | {"messages", "max_tokens", "system", "top_k", "stop_sequences",
        "thinking", "output_config", "output_format", "cache_control"},
    "responses": COMMON | {"input", "instructions", "max_output_tokens", "include", "store",
        "background", "text", "reasoning", "parallel_tool_calls", "truncation", "stream_options",
        "max_tool_calls", "top_logprobs"},
}
CONTENT = frozenset((
    "message", "text", "input_text", "output_text", "refusal", "tool_use", "tool_result",
    "function", "function_call", "function_call_output", "thinking", "redacted_thinking",
    "reasoning", "summary_text", "reasoning_text", "ephemeral",
))


def settings():
    """Read a private, operator-managed file, including on rotation.

    No vendor credential is expected here. Each value is a restricted gateway
    key which may only address an operator-selected group on this one origin.
    """
    filename = os.getenv("EDONE_SUB2API_CONFIG")
    if not filename:
        return "", {}
    try:
        return read_config(Path(filename))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RecursionError):
        raise Problem(503, "网关配置不可用，请检查服务地址、通道密钥与配置文件权限") from None


def connect(channel):
    origin, channels = settings()
    require(channel in channels, "网关通道尚未就绪，请联系管理员", 503)
    return origin, channels[channel]


def client():
    return httpx.AsyncClient(timeout=httpx.Timeout(145.0, connect=6.0, write=15),
                             follow_redirects=False, trust_env=False)


def headers(secret):
    return {"Authorization": "Bearer " + secret, "Accept-Encoding": "identity",
            "Content-Type": "application/json"}


async def catalog(channel):
    origin, secret = connect(channel)
    try:
        async with client() as http:
            async with http.stream("GET", origin + "/v1/models", headers=headers(secret), timeout=12) as reply:
                require(reply.status_code == 200, upstream_error(reply.status_code), 502)
                return model_ids(await read_json(reply), secret)
    except httpx.HTTPError:
        raise Problem(502, "暂时无法获取网关模型列表") from None


def model_ids(data, secret):
    items = data.get("data")
    require(isinstance(items, list), "服务未返回兼容的模型目录，可手动填写模型 ID", 502)
    return sorted({m["id"] for m in items if isinstance(m, dict) and isinstance(m.get("id"), str)
                   and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:/+-]{0,119}", m["id"])
                   and secret not in m["id"]})[:500]


async def direct_catalog(url, secret):
    try:
        async with asyncio.timeout(15), client() as http:
            req = await endpoint_url.build_request(http, "GET", url, "models", headers=headers(secret), timeout=12)
            reply = await http.send(req, stream=True)
            try:
                if reply.status_code in (401, 403):
                    raise Problem(502, "服务商拒绝访问，请核对 API Key 和模型列表权限")
                require(reply.status_code == 200, "无法读取模型列表，请核对 Base URL 或手动填写模型 ID", 502)
                return model_ids(await read_json(reply), secret)
            finally:
                await reply.aclose()
    except (httpx.HTTPError, TimeoutError):
        raise Problem(502, "无法连接模型服务，请检查 Base URL 后重试") from None


def upstream_error(code):
    if code == 429:
        return "模型通道已限流，请稍后重试"
    if code in (401, 402, 403):
        return "模型通道授权或余额异常，请联系管理员"
    if code in (400, 404, 413, 422):
        return "模型不支持该请求，请核对模型、接口和参数"
    return "模型服务暂时不可用，请稍后再试"


async def read_json(reply):
    data = bytearray()
    async for part in reply.aiter_bytes():
        require(len(data) + len(part) <= MAX_REPLY, "模型返回内容过大", 502)
        data.extend(part)
    try:
        obj = json.loads(data)
        if not isinstance(obj, dict) or obj.get("error"):
            raise ValueError
        return obj
    except (ValueError, RecursionError):
        raise Problem(502, "模型返回内容格式异常") from None


def body_json(raw):
    require(len(raw) <= MAX_INPUT, "输入过长，请缩短内容后重试", 413)
    try:
        obj = json.loads(raw.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError
        dump(obj).encode()
        return obj
    except (ValueError, RecursionError):
        raise Problem(400, "需要 UTF-8 JSON 对象") from None


def text_only(value, depth=0):
    require(depth <= 48, "请求结构过深", 400)
    if isinstance(value, list):
        for v in value:
            text_only(v, depth+1)
    elif isinstance(value, dict):
        # No files, remote fetches, state handles or provider-side tools using
        # a shared service identity. Local function tool definitions are fine.
        if "type" in value:
            require(isinstance(value["type"],str) and value["type"] in CONTENT,
                    "算力中心当前仅开放文本和本地函数调用", 400)
        require(not value.keys() & {"image_url","audio","file_id","file_url","video_url",
                "input_audio","attachments","server_url","container_id","vector_store_ids"},
                "不支持远程资源或共享文件", 400)
        for k,v in value.items():
            # An already executed client function may have arbitrary input
            # properties. Its JSON is model context, not a content block.
            if value.get("type")=="tool_use" and k=="input":
                continue
            text_only(v, depth+1)


def validate(body, endpoint, uid):
    require(endpoint in ENDPOINTS, "不支持的模型接口", 404)
    require(isinstance(body.get("model"), str) and len(body["model"]) <= 120, "缺少模型名称", 400)
    require(isinstance(body.get("stream", False), bool), "stream 必须为布尔值", 400)
    require(not body.get("background") and body.get("n", 1) == 1 and body.keys() <= FIELDS[endpoint],
            "请使用单次文本请求，移除不支持的参数、外部工具和历史引用", 400)
    tools = body.get("tools", [])
    require(isinstance(tools, list) and all(isinstance(t, dict) and
            (t.get("type") == "function" or (endpoint == "messages" and "type" not in t))
            for t in tools), "仅支持本地函数工具", 400)
    for field in ("messages", "input", "system", "instructions"):
        text_only(body.get(field))
    if endpoint == "responses":
        require(isinstance(body.get("input"), (str, list)) and body["input"], "缺少 input", 400)
        body["store"] = False
    else:
        require(isinstance(body.get("messages"), list) and body["messages"], "缺少 messages", 400)
        if "store" in body:
            body["store"] = False
    if endpoint == CHAT and body.get("stream"):
        body["stream_options"] = {"include_usage": True}
    # Don't let a client assert other tenants' user or cache identifiers.
    for name in ("metadata", "user_id", "user", "safety_identifier", "prompt_cache_retention"):
        body.pop(name, None)
    partition = "edone_" + digest(uid)[:32]
    if "prompt_cache_key" in body:
        body["prompt_cache_key"] = partition
    if endpoint == "messages":
        body["metadata"] = {"user_id": partition}
    limits = [k for k in ("max_output_tokens", "max_tokens", "max_completion_tokens") if k in body]
    output_key = "max_output_tokens" if endpoint == "responses" else "max_tokens"
    if endpoint == CHAT and ("max_completion_tokens" in limits or
                             (not limits and body["model"].startswith(("gpt-5", "gpt-6", "o1", "o3", "o4")))):
        output_key = "max_completion_tokens"
    require(not limits or limits == [output_key], "请仅使用该接口支持的一个输出上限参数", 400)
    requested = body.get(output_key)
    require(not limits or (type(requested) is int and 0 < requested <= 131072), "输出上限无效", 400)
    # Reserve the byte length of the serialized input plus protocol overhead;
    # final accounting always prefers the gateway's usage over an estimate.
    incoming = len(dump(body).encode()) + 64
    return incoming, requested, output_key


def explicit_cache(body):
    # Only actual content blocks and tool definitions can select the explicit
    # cache tariff. Do not treat a string or a tool's JSON arguments as flags.
    def marked(block):
        return isinstance(block, dict) and isinstance(block.get("cache_control"), dict)
    if marked(body):
        return True
    for field in ("tools", "messages", "input", "system"):
        if not isinstance(body.get(field), list):
            continue
        for item in body[field]:
            if marked(item) or (isinstance(item, dict) and isinstance(item.get("content"), list)
                                and any(marked(block) for block in item["content"])):
                return True
    return False


class Usage:
    """Merge cumulative stream counters. Only Anthropic-style input excludes caches."""
    def __init__(self):
        self.input = self.output = None
        self.read = self.write = self.long_write = 0
        self.invalid = False
        self.start_only = False

    def add(self, obj):
        if not isinstance(obj, dict):
            return
        for source in (obj, obj.get("message"), obj.get("response")):
            if not isinstance(source, dict) or not isinstance(source.get("usage"), dict):
                continue
            u = source["usage"]

            def count(data, *fields):
                for field in fields:
                    if not isinstance(data, dict) or data.get(field) is None:
                        continue
                    value = data[field]
                    if type(value) is int and 0 <= value <= 10_000_000:
                        return value
                    self.invalid = True
                return None

            inp = count(u, "prompt_tokens", "input_tokens")
            out = count(u, "completion_tokens", "output_tokens")
            details = u.get("prompt_tokens_details") or u.get("input_tokens_details") or {}
            details = details if isinstance(details, dict) else {}
            read = count(u, "prompt_cache_hit_tokens", "cache_read_input_tokens", "cached_tokens")
            if read is None:
                read = count(details, "cached_tokens", "cache_read_tokens")
            miss = count(u, "prompt_cache_miss_tokens")
            if read is None and miss is not None and inp is not None:
                read = inp - miss
            if read is not None:
                if read < 0:
                    self.invalid = True
                self.read = max(self.read, read)

            creation = u.get("cache_creation") or details.get("cache_write_tokens_details") or {}
            short = count(creation, "ephemeral_5m_input_tokens", "ttl_5m_tokens", "ttl_30m_tokens")
            extended = count(creation, "ephemeral_1h_input_tokens", "ttl_1h_tokens", "ttl_12h_tokens")
            writes = count(u, "cache_creation_input_tokens", "cache_write_tokens")
            if writes is None:
                writes = count(details, "cache_write_tokens", "cache_creation_input_tokens")
            if writes is not None or short is not None or extended is not None:
                if writes is None:
                    writes = (short or 0) + (extended or 0)
                if (short or 0) + (extended or 0) > writes:
                    self.invalid = True
                if writes >= self.write + self.long_write:
                    self.long_write = extended if extended is not None else self.long_write
                    self.write = writes - self.long_write

            if inp is not None:
                if "prompt_tokens" not in u and ("cache_read_input_tokens" in u
                        or "cache_creation_input_tokens" in u or "cache_creation" in u):
                    inp += self.read + self.write + self.long_write
                self.input = max(self.input or 0, inp)
            if out is not None:
                self.start_only = obj.get("type") == "message_start"
                self.output = max(self.output or 0, out)
            # Reasoning tokens are already included in billed output.
            total = count(u, "total_tokens")
            if total and self.input is not None and total >= self.input:
                self.output = max(self.output or 0, total - self.input)

    def result(self):
        if (self.invalid or self.start_only or self.input is None or self.output is None
                or not self.input + self.output or self.input < self.read + self.write + self.long_write):
            return None
        return Metered(self.input, self.output, self.read, self.write, self.long_write)


class Delivery:
    def __init__(self, ident):
        self.ident = ident
        self.start = time.monotonic()
        self.http = self.reply = None
        self.provider_secret = None
        self.usage = Usage()
        self.closed = False

    async def close(self, state, code, settled=False):
        if self.closed:
            return
        self.closed = True
        with anyio.CancelScope(shield=True):
            try:
                try:
                    if self.reply:
                        await self.reply.aclose()
                finally:
                    if self.http:
                        await self.http.aclose()
            finally:
                await run_in_threadpool(budget.finish, self.ident, self.start, state, code,
                                        self.usage.result() if settled else None)

    async def events(self):
        complete = False
        try:
            async with asyncio.timeout_at(self.deadline):
                length = 0
                async for line in self.reply.aiter_lines():
                    length += len(line)
                    if len(line) > MAX_LINE or length > MAX_REPLY:
                        raise ValueError
                    if self.provider_secret and self.provider_secret in line:
                        raise ValueError
                    if line.startswith("data:"):
                        part = line[5:].strip()
                        if part == "[DONE]":
                            complete = True
                        elif part:
                            obj = json.loads(part)
                            if self.provider_secret and dump(self.provider_secret)[1:-1] in dump(obj):
                                raise ValueError
                            if (not isinstance(obj, dict) or obj.get("error") or obj.get("type") in (
                                    "error", "response.failed") or
                                    isinstance(obj.get("response"),dict) and obj["response"].get("error")):
                                raise ValueError
                            self.usage.add(obj)
                            if obj.get("type") in ("message_stop", "response.completed", "response.incomplete"):
                                complete = True
                    yield (line + "\n").encode()
                if not complete:
                    raise ValueError
        except (ValueError, RecursionError, httpx.HTTPError, TimeoutError):
            complete = False
            yield b'\nevent: error\ndata: {"error":{"message":"Model stream interrupted","type":"upstream_error"}}\n\n'
        finally:
            await self.close("ok" if complete else "interrupted", 200 if complete else 502, complete)

    async def deliver(self, entry, endpoint, body):
        streaming = dispatched = False
        state, code, settled = "failed", 502, False
        self.deadline = asyncio.get_running_loop().time() + TOTAL_SECONDS
        try:
            async with asyncio.timeout_at(self.deadline):
                is_direct = entry["channel"] == direct.CHANNEL
                if is_direct:
                    origin, secret = await run_in_threadpool(direct.destination, entry)
                    self.provider_secret = secret
                else:
                    origin, secret = connect(entry["channel"])
                self.http = client()
                h = headers(secret)
                if endpoint == "messages":
                    h["anthropic-version"] = "2023-06-01"
                    h["x-api-key"] = secret
                content = dump(body).encode()
                if is_direct:
                    req = await endpoint_url.build_request(self.http, "POST", origin, endpoint,
                                                           headers=h, content=content)
                else:
                    req = self.http.build_request("POST", origin+"/v1/"+endpoint, headers=h, content=content)
                dispatched = True
                self.reply = await self.http.send(req, stream=True)
                status = self.reply.status_code
                if status != 200:
                    dispatched = False
                    raise Problem(status if status in (400, 413, 422, 429) else 502, upstream_error(status))
                if body.get("stream"):
                    require("text/event-stream" in self.reply.headers.get("content-type", ""),
                            "模型不支持流式输出", 502)
                    response = StreamReply(self)
                    streaming = True
                    return response
                obj = await read_json(self.reply)
                require(not is_direct or dump(secret)[1:-1] not in dump(obj), "模型返回内容异常", 502)
                self.usage.add(obj)
                response = JSONResponse(obj)
                state, code, settled = "ok", 200, True
                return response
        except Problem as e:
            state, code = "interrupted" if dispatched else "failed", e.status
            raise
        except (httpx.ConnectError, httpx.ConnectTimeout):
            dispatched = False
            raise Problem(502, "无法连接模型网关，请稍后重试") from None
        except (httpx.HTTPError, TimeoutError, ValueError, RecursionError):
            # The overall deadline can expire during destination lookup, before send.
            if not dispatched:
                raise Problem(502, "模型请求未发出，请稍后重试") from None
            state = "interrupted"
            raise Problem(502, "模型请求中断，请检查用量后重试") from None
        finally:
            if not streaming:
                if dispatched and not settled:
                    state = "interrupted"
                await self.close(state, code, settled)


class StreamReply(StreamingResponse):
    """A disconnect may happen while sending the headers, before iteration."""
    def __init__(self, delivery):
        self.delivery = delivery
        super().__init__(delivery.events(), media_type="text/event-stream",
                         headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                try:
                    await self.body_iterator.aclose()
                finally:
                    await self.delivery.close("interrupted", 499)
