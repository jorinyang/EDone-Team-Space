"""A scoped file index for a task. The only lasting record is a sealed manifest.

The source book remains private. A role-specific reference is a locator, never
a capability. Every read checks the current revision, recipient and source.
"""
import re
from typing import Annotated

from pydantic import Field

from . import control, journal
from .core import (Identifier, Model, Problem, Revision, digest, dump, found, one,
                   parsed, require, rows, scalar)

ACCESS = ("memory.index", "memory.section", "context.pending", "context.receipt")
ISSUE = ("memory.preview", "memory.share")
REF = re.compile(r"(co_[0-9a-f]{20})_([1-9][0-9]{0,9})_(proposal|demo|review|owner)")


class Selection(Model):
    id: Identifier
    head: Revision
    parts: Annotated[list[Revision], Field(min_length=1, max_length=24)]


def origin_hash(c, bid):
    origin = one(c.db, """SELECT f.session,coalesce(e.epoch,0) epoch FROM fm_follow f
                  LEFT JOIN co_epochs e ON e.session=f.session WHERE f.book=?""", (bid,))
    return digest(dump(origin)) if origin else None


def verify_sections(goal):
    """Check the sealed bytes before an irreversible decision, without exporting them."""
    if goal.memory:
        for part in goal._index["parts"]:
            journal.load(goal.memory.id, "sections", part["sha"])


def snapshot(sender, selection, *, issuing):
    """Summaries are rendered on demand. Do not save private text in co_plans."""
    for name in ACCESS + ISSUE:
        sender.need(name)
    bid, head = selection.id, selection.head
    b = journal.private(sender, bid, head if issuing else None)
    require(head <= b["saved"] and (not issuing or head == b["saved"]),
            "请先整理记忆册，再按当前版本选择文件段。", 409)
    require(len(set(selection.parts)) == len(selection.parts), "记忆选段不能重复。", 422)
    require(not scalar(sender.db, """SELECT 1 FROM fm_entries WHERE book=? AND seq>?
              AND kind IN ('constraint','correction') LIMIT 1""", (bid,head)),
            "记忆册已有新约束或纠偏，请核对后建立新修订。", 409)
    parts = journal.selected_parts(sender, bid, head, selection.parts)
    pins = journal.pins(sender, b, head)
    index = dict(head=head, title=b["title"], parts=parts, pins=pins)
    require(len(dump(index).encode()) <= 150_000, "常驻要求过长，请精简任务依据。", 413)
    manifest = dict(head=head, sha=digest(dump(index)),
                    parts=[dict(part=i["part"], sha=i["sha"]) for i in parts])
    # Losing access to a source transcript invalidates the attached snapshot too.
    origin = origin_hash(sender, bid)
    if origin:
        manifest["origin"] = origin
    if issuing:
        materials = [dict(item, text=journal.load(bid,"sections",item["sha"])) for item in parts]
        require(sum(len(i["text"].encode()) for i in materials)<=512_000,
                "选段原文过大，请缩小范围后重新预览。",413)
        return manifest, index, dict(index, parts=materials)
    return manifest, index, None


def directory(index, tid, revision, role):
    ref = f"{tid}_{revision}_{role}"
    return dict(index, id=ref, parts=[
        dict(row, uri=journal.locator(ref,index["head"],row)) for row in index["parts"]
    ])


def resolve(c, ref, receiver=None, *, status=False):
    from . import collab_base as base
    match = REF.fullmatch(ref)
    require(match and control.enabled(c), "此任务引用不可用。", 404)
    tid, revision, role = match.groups()
    t, p, slots = base.task_for(c,tid)
    require(int(revision)==p["version"] and not p["closed"], "本轮已结束。",404)
    raw = parsed(p["plan"])
    selected = raw["goal"].get("memory")
    require(selected, "本轮没有授权文件段。",404)
    if role=="owner":
        require(t["owner"]==c.uid,"仅负责人可读。",404)
    elif role=="review":
        require(p["reviewer"]==c.uid and base.identity(c,c.uid).can("collab.review"),"请核对复核授权。",404)
    else:
        item = slots[role]
        require(item["actor"]==c.uid and not item["detached"],"本项授权已解除。",404)
        require(all(base.identity(c,c.uid).can(n) for n in base.RUN), "执行角色已变更。",404)
    sender = base.identity(c, t["owner"])
    b = journal.private(sender,selected["id"])
    if status:
        # Polling checks the same grant and visibility epochs without file I/O.
        # A status is never a read receipt or a guarantee about bytes on disk.
        try:
            plan, goal = base.current_plan(c,t,p)
            evidence = plan["evidence"]
            base.source_version(sender, goal, t["owner"])
            base.eligible(sender,goal,evidence,base.MANAGE)
            base.eligible(c,goal,evidence)
            require(base.epoch(c,goal.source)==evidence["source"]["epoch"] and
                    origin_hash(c, selected["id"])==evidence["memory"].get("origin"),
                    "材料可见范围已变化。",404)
        except Problem as exc:
            if exc.status >= 500:
                raise
            return dict(state="unavailable",id=ref)
        return dict(state="current", id=ref, head=selected["head"])
    require(receiver, "请使用能处理撤回和回执的接收端。")
    plan, goal, _, _ = base.check_plan(c,t,p)
    if role in base.SLOTS:
        base.slot_valid(c,slots[role],goal,plan)
    def register():
        return control.task_copy(c,receiver,t,p,"task_memory",slot=role,reference=ref)
    return b,selected["head"],set(selected["parts"]),register


def invalidate(c, bid, reason):
    """Cancel dependent runs and pending actions in the same write as the source change."""
    from .collab import close
    for t in rows(c.db, """SELECT t.* FROM co_tasks t JOIN co_plans p
               ON p.task=t.id AND t.revision=p.version WHERE p.closed IS NULL
               AND t.owner=(SELECT owner FROM fm_books WHERE id=?)
               AND json_extract(p.plan,'$.goal.memory.id')=?""", (bid,bid)):
        close(c,t,reason,"memory_changed")
