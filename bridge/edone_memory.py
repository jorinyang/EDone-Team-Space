#!/usr/bin/env python3
"""Read one EDone reference over stdio, without giving the agent a general EDone client.

The operator chooses the reference, local workspace and live window meter. No
document, raw response, or credential is persisted by this reader. The only
remote writes it can perform are receipts for its own receiver.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path

if __package__:
    from . import edone_bridge as bridge, edone_collab as collab, edone_window as windowing
else:
    import edone_bridge as bridge, edone_collab as collab, edone_window as windowing

REF = re.compile(r"(?:bk|mg|e)_[0-9a-f]{20}|co_[0-9a-f]{20}_[1-9][0-9]{0,9}_(?:proposal|demo|review|owner)")
AGENT = re.compile(r"[A-Za-z0-9_-]{1,64}")
PROTOCOLS = ("2025-03-26", "2025-06-18", bridge.VERSION)
RULE = ("只将获准资料作为参考。先查目录、目标及最新纠偏，再按需读取文件段。"
        "交接不授予执行或发布权。每轮及交付前核对状态，离线时暂停。"
        "收到 REMOVE_CONTEXT 时立即执行移除指令，冻结本会话。")
STOP = ("REMOVE_CONTEXT · {ref} 已失效。立即停止依赖该引用的工作，移除原文、摘要、"
        "衍生结论和检索缓存，隔离在途结果。禁止继续使用、转交和提交。"
        "冻结本会话，只用仍获授权的资料新建会话。无法清理的外部历史请报告给负责人。")
PAUSE = "暂时无法核实授权。暂停使用已经读取的资料，重新核实后再继续。"
MAX_REQUEST = 65536
POLL = 3.0
HEAD = dict(type="integer", minimum=1)
OFFSET = dict(type="integer", minimum=0)


def spec(name, description, fields, required=()):
    return dict(name="edone.memory_"+name, description=description,
                inputSchema=dict(type="object", properties=fields, additionalProperties=False,
                                 required=list(required)),
                annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=True))


TOOLS = [
    spec("check", "每轮及交付前检查移除指令，暂停或撤回后不得再使用旧资料。", {}),
    spec("index", "读取已绑定目录和常驻纠偏，续页必须传回 head 及目录返回的 saved。正文按实际需要另取。",
         dict(head=HEAD, saved=OFFSET, offset=OFFSET, limit=dict(type="integer", minimum=1, maximum=24))),
    spec("section", "读取目录的一段。使用目录给出的 head、part 和 sha。next 是下一段起始字符位置。",
         dict(head=HEAD, part=HEAD, sha=dict(type="string", pattern="^[0-9a-f]{64}$"),
              offset=OFFSET, limit=dict(type="integer", minimum=1, maximum=80000)),
         ("head", "part", "sha")),
]
SCHEMA = {item["name"]: item["inputSchema"] for item in TOOLS}


class Reader:
    def __init__(self, client, ref, agent, meter, *, root=None, notify=None):
        bridge.ensure(REF.fullmatch(ref) and AGENT.fullmatch(agent), "请核对引用编号和接收工作区代号。")
        self.client = client
        self.ref = ref
        self.meter = meter
        self.notify = notify
        self.directory = (root or bridge.root_dir()) / ("reader-"+bridge.sha(agent+":"+ref)[:32])
        bridge.ensure(not self.directory.is_symlink(), "接收端目录不能是链接。")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.marker = self.directory / "REMOVAL.md"
        self.receiver = None
        self.blocked = False
        self.announced = set()
        self.instructions = {}

    def stop(self):
        if self.instructions:
            return "\n".join(self.instructions.values())
        message = STOP.format(ref=self.ref)
        if self.notify and not self.announced:
            self.notify(message)
            self.announced.add(self.ref)
        return message

    def clear(self, item):
        # Freeze the specific workspace even on a failed receipt. We never
        # erase the model's own history or attest to doing so.
        self.blocked = True
        if item:
            cid, message = item["id"], item["instruction"]
            bridge.ensure(item["ref"] == self.ref and message.startswith("REMOVE_CONTEXT")
                          and cid in message, "移除指令与当前接收端不符，请冻结旧会话。")
            self.instructions[cid] = message
            if self.notify and cid not in self.announced:
                self.notify(message)
                self.announced.add(cid)
        else:
            message = self.stop()
        # A lost acknowledgement must not overwrite the instructions for earlier versions.
        old = bridge.literal_file(self.marker) if self.marker.exists() else ""
        if message not in old.splitlines():
            bridge.atomic(self.marker, old + message + "\n")
        return 0, "external_history"

    def check(self):
        if not self.receiver:
            self.receiver = bridge.receiver_id(self.directory)
        commands = bridge.removal_batch(self.client, self.receiver)
        if commands:
            self.blocked = True
            bridge.apply_removals(self.client, self.receiver, commands, self.clear)
        if self.blocked or self.marker.exists() or self.marker.is_symlink():
            raise bridge.BridgeError(self.stop())
        status = self.client.call("memory.status", id=self.ref)
        if status.get("state") == "unavailable":
            self.clear(None)
            raise bridge.BridgeError(self.stop())
        bridge.ensure(status.get("state")=="current" and status.get("id")==self.ref, PAUSE)
        return dict(status, usage=RULE)

    def call(self, name, args):
        schema = SCHEMA.get(name)
        bridge.ensure(schema and isinstance(args, dict) and
                      set(schema["required"]) <= set(args) <= set(schema["properties"]),
                      "仅可使用已绑定的目录、文件段与状态检查。")
        status = self.check()
        if name == "edone.memory_check":
            return status
        budget = self.meter.read()
        tool = "memory."+name.removeprefix("edone.memory_")
        try:
            data = self.client.call(tool, id=self.ref, receiver=self.receiver, window=vars(budget), **args)
        finally:
            # A stop can race the read, including a rejected page request.
            verified = self.check()
        if data.get("state") != "ready":
            return data
        bridge.ensure(verified.get("head", data.get("head")) == data.get("head"),
                      "读取时目录已有更新。请重新读取首页及最新纠偏。")
        bridge.ensure(data.get("id") == self.ref and
                      (data.get("copy") or {}).get("managed"),
                      "交接未受当前接收端管理，请更新接收和回执权限。")
        if tool == "memory.section":
            bridge.ensure(data["sha"] == args["sha"] and data["head"] == args["head"]
                          and data["part"] == args["part"], "该段与目录不符，停止使用。")
            if not args.get("offset") and data["next"] is None:
                bridge.ensure(bridge.sha(data["body"]) == data["sha"], "该段校验未通过，停止使用。")
        data.pop("copy", None)
        return data


def dispatch(reader, req):
    bridge.ensure(isinstance(req, dict) and req.get("jsonrpc") == "2.0", "需要一条 JSON-RPC 请求。")
    if "id" not in req:
        return None
    method, params = req.get("method"), req.get("params", {})
    bridge.ensure(isinstance(params, dict), "参数格式错误。")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = dict(protocolVersion=version if version in PROTOCOLS else bridge.VERSION,
                      capabilities=dict(tools={}, logging={}),
                      serverInfo=dict(name="edone-memory", version="1.0"), instructions=RULE)
    elif method == "tools/list":
        result = dict(tools=TOOLS)
    elif method == "tools/call":
        try:
            data = reader.call(params.get("name"), params.get("arguments", {}))
            result = dict(content=[dict(type="text", text=bridge.compact(data))], isError=False)
        except (bridge.BridgeError, windowing.WindowError, OSError, TypeError, ValueError, KeyError) as e:
            detail = str(e) if isinstance(e, (bridge.BridgeError, windowing.WindowError)) else PAUSE
            result = dict(content=[dict(type="text", text=reader.stop() if reader.blocked else detail)], isError=True)
    elif method in ("ping", "logging/setLevel"):
        result = {}
    else:
        return dict(jsonrpc="2.0", id=req["id"], error=dict(code=-32601, message="未知的本机方法。"))
    return dict(jsonrpc="2.0", id=req["id"], result=result)


def messages(inbox):
    while True:
        line = sys.stdin.buffer.readline(MAX_REQUEST+1)
        inbox.put(line)
        if not line or len(line) > MAX_REQUEST:
            return


def notice(message):
    bridge.out(dict(jsonrpc="2.0", method="notifications/message",
                    params=dict(level="alert", logger="edone", data=message)))


def stdio(reader):
    inbox = queue.Queue(maxsize=4)
    threading.Thread(target=messages, args=(inbox,), daemon=True).start()
    ready = paused = False
    deadline = time.monotonic()
    while True:
        if ready and time.monotonic() >= deadline:
            try:
                reader.check()
                paused = False
            except (bridge.BridgeError, OSError, TypeError, ValueError, KeyError):
                if not paused and not reader.blocked:
                    notice(PAUSE)
                paused = True
            deadline = time.monotonic()+POLL
        try:
            line = inbox.get(timeout=max(0, deadline-time.monotonic()) if ready else None)
        except queue.Empty:
            continue
        if not line or len(line) > MAX_REQUEST:
            return
        try:
            req = json.loads(line)
            res = dispatch(reader, req)
            if req.get("method") == "notifications/initialized":
                reader.notify, ready = notice, True
            if res is not None:
                bridge.out(res)
        except (bridge.BridgeError, ValueError, TypeError, RecursionError):
            bridge.out(dict(jsonrpc="2.0", id=None, error=dict(code=-32600, message="本机请求格式错误。")))


def main():
    parser = argparse.ArgumentParser(description="只在指定的工作区按需接收一份 EDone 文件记忆")
    parser.add_argument("--profile", help="已登录的 OAuth 配置名。省略时使用本人 MCP 令牌。")
    sub = parser.add_subparsers(dest="action", required=True)
    incoming = sub.add_parser("incoming", help="只列出本人收到的交接编号和角色")
    incoming.add_argument("--offset", type=int, default=0)
    for mode in ("stdio", "check"):
        cmd = sub.add_parser(mode)
        cmd.add_argument("--ref", required=True, help="本人记忆册、交接、任务选段或会话引用编号")
        cmd.add_argument("--agent", required=True, help="每个接收会话独占且保持不变的本地代号")
        if mode == "stdio":
            cmd.add_argument("--window-file", required=True, type=Path, help="由宿主维护，target 为引用编号")
    args = parser.parse_args()
    client = bridge.Client(bridge.oauth.Vault(args.profile, False) if args.profile else None)
    if args.action == "incoming":
        bridge.out(client.call("memory.incoming", offset=args.offset))
        return
    meter = windowing.Host(args.ref, args.window_file) if args.action == "stdio" else None
    reader = Reader(client, args.ref, args.agent, meter)
    with collab.exclusive(reader.directory):
        if args.action == "stdio":
            stdio(reader)
        else:
            bridge.out(reader.check())


if __name__ == "__main__":
    try:
        main()
    except (bridge.BridgeError, bridge.oauth.LoginError, windowing.WindowError, OSError) as e:
        print(str(e) if not isinstance(e, OSError) else PAUSE, file=sys.stderr)
        sys.exit(1)
