"""Convert one explicitly chosen chat export locally. No history directory discovery."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

if __package__:
    from . import edone_history as history
else:
    import edone_history as history

MAX = 24 * 1024**2
HIDDEN = {"analysis", "thinking", "redacted_thinking", "reasoning", "tool_use", "tool_result", "tool_call"}
PRIVATE = re.compile(r"<(?:think|analysis|reasoning|thinking|tool_call|tool_result|system-reminder)(?:[ >])", re.I)
require = history.ensure


def sha(data):
    return hashlib.sha256(data).hexdigest()


def visible(item):
    return (isinstance(item, dict) and item.get("visible") is not False and
            not any(item.get(k) for k in ("hidden", "internal", "isHidden", "isMeta", "isSidechain")) and
            item.get("visibility") not in ("hidden", "internal") and
            item.get("channel") not in HIDDEN and item.get("phase") not in HIDDEN and
            item.get("recipient") in (None, "all"))


def unpack(data):
    try:
        import zstandard as zstd
    except ImportError as exc:
        raise history.HistoryError("DSH 压缩稿需要安装 zstandard。普通 JSON 文件无需此依赖。") from exc
    raw = bytearray()
    reader = None
    remaining = memoryview(data)
    # Small pieces also bound the expansion before checking the total. Require a
    # complete final frame; a partial but still parseable JSON prefix is not enough.
    try:
        while remaining:
            if reader is None or reader.eof:
                frame = zstd.get_frame_parameters(bytes(remaining[:18]))
                require(frame.window_size <= MAX, "压缩窗口超过 24 MiB。")
                reader = zstd.ZstdDecompressor(max_window_size=MAX).decompressobj()
            step = 128
            chunk = bytes(remaining[:step])
            raw.extend(reader.decompress(chunk))
            require(len(raw) <= MAX, "解压后的文件超过 24 MiB。")
            used = len(chunk)-len(reader.unused_data)
            require(used > 0, "无法继续解压当前记录。")
            remaining = remaining[used:]
        require(reader and reader.eof, "DSH 会话尚未完整写入，请先关闭并重新导出。")
    except zstd.ZstdError as exc:
        raise history.HistoryError("无法读取完整的 Zstandard 帧。") from exc
    return bytes(raw)


def unique(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), "导出包含重复字段。")
    return value


def decode(raw):
    try:
        s = raw.decode("utf-8-sig")
        try:
            parsed = json.loads(s, object_pairs_hook=unique)
        except json.JSONDecodeError:
            parsed = [json.loads(line, object_pairs_hook=unique) for line in s.split("\n") if line.strip()]
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise history.HistoryError("需要完整的 UTF-8 JSON 或逐行 JSON 文件。") from exc
    if isinstance(parsed, dict):
        if "events" in parsed or "messages" in parsed:
            require(visible(parsed) and ("events" in parsed) != ("messages" in parsed),
                    "导出容器标记为非公开或存在多份消息流。")
            return parsed.get("events", parsed.get("messages")), parsed
        parsed = [parsed]
    return parsed, {}


def text_only(value):
    if isinstance(value, str):
        return value
    require(isinstance(value, list), "可见消息缺少正文。")
    texts = []
    for part in value:
        require(isinstance(part, dict), "未识别的消息片段。")
        if not visible(part) or part.get("type") in HIDDEN:
            continue
        require(part.get("type") in ("text", "input_text", "output_text") and
                isinstance(part.get("text"), str), "含附件或未识别片段，请先单独核对后整理纯文字稿。")
        texts.append(part["text"])
    return "".join(texts)


def convert(raw, corrections=()):
    rows, wrapper = decode(raw)
    require(isinstance(rows, list) and 0 < len(rows) <= 100000 and all(isinstance(r, dict) for r in rows),
            "会话记录数量或格式无效。")
    ids, families, paired = set(), set(), []
    headers = 0

    def origin(sid):
        if sid is not None:
            require(isinstance(sid, str) and sid.strip() and len(sid) < 512, "来源编号无效。")
            ids.add(sid)

    origin(wrapper.get("sourceId"))
    for record in [wrapper, *rows]:
        origin(record.get("sessionId"))
        origin(record.get("session_id"))
        typ = record.get("type")
        if typ == "session":
            headers += 1
            require(record.get("version") == 4, "当前只支持带完整头部的 DSH v4 会话。")
            families.add("DSH")
            origin(record.get("id"))
        elif typ in ("user/message", "assistant/message"):
            families.add("DSH")
        elif typ in ("session_meta", "event_msg", "response_item"):
            families.add("Codex")
            p = record.get("payload")
            require(isinstance(p, dict), "Codex 事件不完整。")
            if typ == "session_meta":
                headers += 1
                origin(p.get("id"))
            if typ == "event_msg" and p.get("type") == "user_message" and visible(record) and visible(p):
                paired.append(p.get("message"))
        elif typ in ("user", "assistant") and "message" in record:
            families.add("Claude Code")
    require(len(ids) <= 1 and len(families) <= 1, "文件混入多个会话或框架，请先按来源拆分。")
    host = next(iter(families), "manual")
    require(not wrapper.get("host") or wrapper["host"] == host, "请选取原始导出文件。")
    if host in ("DSH", "Codex"):
        require(headers == 1, "需要唯一的会话版本头。")
    if host != "manual":
        require(len(ids) == 1, "没有找到原生会话编号。")

    entries = []

    def emit(kind, value):
        require(kind in history.LABELS and kind != "handoff", "可见记录包含未知类型。")
        text = text_only(value)
        if not text.strip():
            return
        require(len(text) <= 200000 and not PRIVATE.search(text), "存在隐藏片段或超出单条上限。")
        entries.append(dict(kind=kind, text=text))

    matched = 0
    for row in rows:
        if not visible(row):
            continue
        tag = row.get("type")
        if host == "DSH":
            d = row.get("data")
            if not visible(d):
                continue
            source, msg = d.get("source"), d.get("message")
            if tag == "user/message" and visible(source) and source.get("kind") == "user":
                require(d.get("role") == "user", "DSH 用户来源不一致。")
                emit("user", d.get("content"))
            if tag == "assistant/message" and visible(msg):
                require(msg.get("role") in (None, "assistant"), "DSH 答复来源不一致。")
                emit("assistant", msg.get("content"))
        elif host == "Claude Code":
            if tag in ("user", "assistant"):
                msg = row.get("message")
                require(row.get("sessionId") in ids and isinstance(msg, dict) and msg.get("role") == tag,
                        "Claude Code 内外身份或会话编号不一致。")
                if visible(msg):
                    emit(tag, msg.get("content"))
        elif host == "Codex":
            msg = row.get("payload")
            if tag != "response_item" or not visible(msg) or msg.get("type") != "message":
                continue
            if msg.get("role") == "user":
                text = text_only(msg.get("content"))
                if matched < len(paired) and text == paired[matched]:
                    emit("user", text)
                    matched += 1
                else:
                    require(text.lstrip().startswith("<environment_context>") and
                            text.rstrip().endswith("</environment_context>"), "无法逐条确认 Codex 用户输入。")
            if msg.get("role") == "assistant" and msg.get("phase") in (
                    None, "final_answer", "final", "milestone", "commentary"):
                kind = "milestone" if msg.get("phase") in ("commentary", "milestone") else "assistant"
                emit(kind, msg.get("content"))
        else:
            kind = row.get("kind", row.get("role"))
            if row.get("role", kind) in history.IGNORED or tag in history.IGNORED:
                continue
            require(tag in (None, "message", kind) and row.get("role", kind) == kind,
                    "原话身份与事件类型不一致。")
            emit(kind, row.get("text", row.get("content")))
    require(matched == len(paired), "缺少配对的用户消息。")
    require(entries and entries[0]["kind"] == "user", "缺少开头的用户原话。")
    if host != "manual":
        require(any(e["kind"] in ("assistant", "milestone") for e in entries), "原生记录不含完整的可见答复。")
    total = 0
    for entry in entries:
        if entry["kind"] in history.KEEP:
            total += 1
            if total in corrections:
                entry["kind"] = "correction"
    require(all(type(i) is int and 1 < i <= total for i in corrections), "请以从 2 开始的用户消息序号标记纠偏。")
    kept, _ = history.clean(entries)
    require(len(kept) == len(entries), "请先核对重复的补充说明。")
    pairs = [[e["kind"], e["text"]] for e in entries]
    checksum = sha(json.dumps(pairs, ensure_ascii=False, separators=(",", ":")).encode())
    return dict(format="edone.visible.v1", host=host, sourceId=next(iter(ids), checksum),
                selected_sha256=checksum, events=entries, counts=history.counts(entries),
                records=len(rows), omitted_records=len(rows)-len(entries))


def prepare(filename, output, corrections=()):
    src, dest = Path(filename), Path(output)
    require(src.is_file() and not src.is_symlink() and 0 < src.stat().st_size <= MAX,
            "请选择一份不超过 24 MiB 的普通会话文件。")
    require(dest.suffix.lower() == ".json" and not dest.exists() and not dest.is_symlink(),
            "请指定新的 .json 审阅稿路径，不会替换现有文件。")
    raw = src.read_bytes()
    require(len(raw) <= MAX, "文件在读取时变大。")
    data = convert(unpack(raw) if src.suffix.lower() in (".zst", ".zstd") else raw, corrections)
    data["original_sha256"] = sha(raw)
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    require(len(body) <= MAX, "审阅稿超过浏览器文件上限。")
    import os
    with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(body)
    return {k: v for k, v in data.items() if k not in ("sourceId", "events")}
