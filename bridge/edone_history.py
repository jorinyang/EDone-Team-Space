"""A lossless, length-delimited visible conversation record and explicit local import.

This module only accepts content supplied by the caller. It never scans an agent,
loads tool arguments, or imports hidden analysis, system messages or developer data.
"""
from __future__ import annotations
from collections import Counter
from hashlib import sha256
import json,re

PREFIX="# EDone协作记录 · 1\n\n"
LABELS={"assistant":"智能体输出原文","milestone":"阶段成果原文","user":"用户原话","correction":"用户纠偏","constraint":"约束","decision":"决策与依据",
        "attempt":"放弃的方向","failure":"失败与经验","result":"结果与证据","next":"尚待处理","handoff":"交接说明"}
KEEP=("user","correction")
VERBATIM=KEEP+("assistant","milestone")
IGNORED={"tool","tool_call","tool_use","tool_result","function_call","function_call_output","tool_output",
         "function","command_execution","progress","status","log","heartbeat","commentary","analysis",
         "reasoning","thinking","redacted_thinking","system","developer"}
MAX_EVENTS=4000
MAX_CHARS=2000000
HEADER=re.compile(r"## ([0-9]{1,4}) · ([^·\n]{1,14}) · ([0-9]{1,8}) 字\n\n")
KINDS={v:k for k,v in LABELS.items()}
class HistoryError(ValueError):pass
def ensure(value,message):
    if not value:raise HistoryError(message)
def counts(events):
    freq=Counter(v["kind"] for v in events)
    return dict(input_count=freq["user"]+freq["correction"],correction_count=freq["correction"],
                output_count=freq["assistant"],milestone_count=freq["milestone"],total=len(events),counts=dict(freq))
def clean(events,previous=()):
    """Never merge explicit user turns, including repeated corrections.

    Collapse exact repeated machine summaries inside each instruction block.
    Preserve identically-worded outcomes that followed a new user direction.
    """
    kept=list(previous);first=len(kept)
    seen=set()
    for old in reversed(kept):
        if old['kind'] in VERBATIM:break
        seen.add((old['kind'],old['text']))
    ignored=duplicates=0
    for item in events:
        ensure(isinstance(item,dict) and isinstance(item.get("kind"),str),"需要逐项提供事件类型。")
        k=item["kind"]
        if k in IGNORED:
            ignored+=1;continue
        ensure(k in LABELS,"不能识别事件类型，请将可公开内容整理为约定的事件。")
        text=item.get("text")
        ensure(isinstance(text,str) and text.strip() and "\0" not in text,"有效事件需要完整文字，不能用空白代替。")
        ensure(len(text)<=MAX_CHARS,"单条记录太长，请分不同会话保存。")
        if k in VERBATIM:seen.clear()
        elif (k,text) in seen:
            duplicates+=1;continue
        else:seen.add((k,text))
        kept.append(dict(kind=k,text=text))
    ensure(len(kept)<=MAX_EVENTS,"会话超过 4,000 条有效记录，请按任务另建会话。")
    return kept,dict(ignored=ignored,duplicates=duplicates,added=len(kept)-first)

def render(events):
    ensure(events and len(events)<=MAX_EVENTS,"请提供协作记录。")
    parts=[PREFIX]
    for i,event in enumerate(events,1):
        text=event['text']
        parts.extend([f"## {i} · {LABELS[event['kind']]} · {len(text)} 字\n\n",text,"\n\n"])
    raw="".join(parts)
    ensure(len(raw)<=MAX_CHARS,"协作记录超过 200 万字。请分成多份交接，保留用户原文与纠偏。")
    return raw

def parse(raw):
    if not raw.startswith(PREFIX):return None
    pos=len(PREFIX)
    events=[]
    while pos<len(raw):
        m=HEADER.match(raw,pos)
        ensure(m and int(m[1])==len(events)+1 and m[2] in KINDS and len(m[3])<=8,"协作记录的段落头无效。")
        a=m.end();end=a+int(m[3])
        ensure(end>a and raw[end:end+2]=="\n\n","协作记录的长度有误。")
        events.append(dict(kind=KINDS[m[2]],text=raw[a:end]))
        pos=end+2
    ensure(0<len(events)<=MAX_EVENTS and any(e['kind']=='user' for e in events),"协作记录条目不完整。")
    return events

def assemble(process,body=None,prior=None):
    mandatory={"input_count","correction_count","events"}
    ensure(isinstance(process,dict) and mandatory<=set(process)<=mandatory|{"output_count","milestone_count"},
           "请提供输入、纠偏、智能体输出和阶段成果条数及完整事件列表。")
    raw=process["events"]
    ensure(isinstance(raw,list) and 0<len(raw)<=10000,"本次没有可用的协作事件，或一次提交的条目过多。")
    existing=parse(prior) if prior else None
    previous=existing or ([dict(kind="handoff",text=prior)] if prior else [])
    additions,change=clean(raw)
    proof=counts(additions)
    for key in ("input_count","correction_count","output_count","milestone_count"):
        if key in process:
            ensure(type(process[key]) is int and proof[key]==process[key],"原文条数与申报不符，请核对 "+key+"。")
    ensure(existing or any(e['kind']=='user' for e in additions),"首次上传过程需要包含用户原始输入。")
    if body:additions.append(dict(kind="handoff",text=body))
    merged,stats=clean(additions,previous)
    stats["duplicates"]+=change["duplicates"];stats["ignored"]+=change["ignored"]
    ensure(stats["added"]>0,"未发现需要保存的新内容。")
    return render(merged),dict(**counts(merged),**stats)

def text_parts(value):
    if isinstance(value,str):return value
    if isinstance(value,list):
        segments=[]
        for part in value:
            if not isinstance(part,dict):raise HistoryError("请先检查无法读取的消息片段。")
            kind=part.get("type")
            if kind in IGNORED:continue
            ensure(kind in ("text","input_text","output_text") and isinstance(part.get("text"),str),
                   "含有非文本附件或未知片段。请先人工补充所需内容，避免缺失用户输入。")
            segments.append(part["text"])
        return "\n".join(segments)
    raise HistoryError("请检查文字格式。")

def import_visible(data,corrections=()):
    """Convert a chosen JSON/JSONL export. Mark corrections by 1-based user turn.

    For Agent exports, callers must select visible role messages. The curated
    kind/text form supports decision, attempt, failure and result entries.
    """
    rows=data.get("messages",data.get("events")) if isinstance(data,dict) else data
    ensure(isinstance(rows,list) and 0<len(rows)<=100000,"请提供 JSON 消息数组或逐行 JSON。")
    selected=set(corrections)
    ensure(all(type(i) is int and i>0 for i in selected),"纠偏序号从第 1 条用户发言开始计算。")
    events=[];n=0;dropped=0
    for row in rows:
        ensure(isinstance(row,dict),"消息必须是 JSON 对象。")
        if row.get("role") in IGNORED or row.get("channel") in ("analysis","reasoning","thinking") or row.get("visible") is False or row.get("hidden") is True:
            dropped+=1;continue
        if row.get("type")=="response_item" and isinstance(row.get("payload"),dict):
            row=row["payload"]
            if row.get("type")!="message":dropped+=1;continue
        if row.get("type") in ("event_msg","turn_context","session_meta","compacted","token_count"):
            dropped+=1;continue
        visible_stage=(row.get("role")=="assistant" and row.get("recipient") in (None,"all") and
                       (row.get("phase") in ("commentary","milestone") or row.get("channel")=="commentary"))
        if (row.get("type") in IGNORED or row.get("role") in IGNORED or row.get("kind") in IGNORED or
            (row.get("channel") in IGNORED and not (row.get("channel")=="commentary" and visible_stage)) or
            row.get("visible") is False or row.get("hidden") is True or row.get("recipient") not in (None,"all") or row.get("phase") in ("analysis","reasoning","thinking")):
            dropped+=1;continue
        if "kind" in row:
            k=row["kind"]
            if k not in LABELS:raise HistoryError("请将有效消息标记为约定类型。")
            text=row.get("text")
        else:
            role=row.get("role")
            if role=="user":
                parts=row.get("content")
                if isinstance(parts,list) and parts and all(isinstance(p,dict) and p.get("type") in IGNORED for p in parts):
                    dropped+=1;continue
                k="correction" if row.get("correction") is True else "user"
                text=text_parts(parts)
            elif role=="assistant":
                if row.get("channel") not in (None,"commentary","final","final_answer") or row.get("phase") not in (None,"commentary","milestone","final","final_answer"):
                    dropped+=1;continue
                parts=row.get("content")
                if not parts and (row.get("tool_calls") or row.get("function_call")):
                    dropped+=1;continue
                text=text_parts(parts)
                if not text.strip():dropped+=1;continue
                k="milestone" if visible_stage else "assistant"
                category=row.get("category")
                if category:
                    ensure(category in ("decision","constraint","attempt","failure","result","next","assistant","milestone"),"请检查助手输出的类别。")
                    if category=="milestone":k=category
                    elif category!="assistant":events.append(dict(kind=k,text=text));k=category
            else:raise HistoryError("未识别导出结构。请只导出可见对话，或用 kind 和 text 整理条目。")
        if k in KEEP:
            n+=1
            if n in selected:k="correction"
        events.append(dict(kind=k,text=text))
    ensure(not selected or max(selected)<=n,"纠偏序号超出本次用户消息数量。")
    kept,log=clean(events)
    ensure(n and counts(kept)["input_count"]==n,"未找到完整的用户输入。")
    info=counts(kept)
    process=dict(events=kept,**{k:info[k] for k in ("input_count","correction_count","output_count","milestone_count")})
    # A correction-only batch is valid when appending to an existing session.
    render(kept)
    return process,dict(**info,ignored=dropped+log['ignored'],duplicates=log['duplicates'])

def review_input(raw,corrections=()):
    try:data=json.loads(raw)
    except ValueError:
        try:data=[json.loads(line) for line in raw.splitlines() if line.strip()]
        except ValueError:raise HistoryError("请使用 UTF-8 的 JSON 或 JSONL 可见对话。") from None
    return import_visible(data,corrections)
