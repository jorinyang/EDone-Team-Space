"""Claim, delivery, review and locally atomic execution for scoped collaboration."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import Field

from . import control, handoffs, materials, projects, task_memory
from .core import (Identifier, Label, Model, Note, Problem, RawText, Revision, Title,
                   digest, dump, found, insert, key, now, one, parsed, require, rows, scalar, tool, update)
from .collab_base import (Hash, Host, INSPECTABLE, LIFETIME, MANAGE, MAX_OUTPUT, Nonce, READ, REVIEW, RUN,
                          SLOTS, Slot, check_plan, clean, current_run, eligible, event,
                          epoch, identity, label, measured, need, packet, run_valid, slot_valid,
                          target_available, task_for, writable)

ACTIVE = ("running","waiting_input","uncertain")
Use = Annotated[int, Field(ge=0, le=100_000_000)]


class Work(Model):
    task: Identifier
    revision: Revision
    slot: Slot
    host: Host
    device: Label
    window: handoffs.LiveWindow


class Lease(Model):
    id: Identifier
    revision: Revision
    attempt: Revision
    handle: Nonce
    seq: Revision
    turn: Annotated[int, Field(ge=0,le=32)] = 0
    confirmation: Hash | None = None


def peer_reserve(c, t, p, plan, goal, current):
    """Refuse new work when a sibling or reviewer already makes delivery impossible."""
    eligible(identity(c,p["reviewer"]), goal, plan["evidence"], REVIEW)
    peer = next(k for k in SLOTS if k != current)
    slot = found(one(c.db, "SELECT * FROM co_slots WHERE task=? AND version=? AND slot=?",
                     (t["id"],p["version"],peer)))
    slot_valid(c, slot, goal, plan)
    if stopped(c,t["id"],p["version"],peer):
        return 0
    run = current_run(c, slot)
    if not run or run["status"] in ("released","cancelled"):
        return plan["minimum"][peer]
    run_valid(c, run)
    if run["status"] == "submitted":
        output = found(one(c.db, "SELECT * FROM co_outputs WHERE run=?", (run["id"],)))
        verify_output(identity(c,t["owner"]),peer,run,output,goal,p)
    return 0


def first_output(c, p, goal):
    """Identify the exact submission without exposing its body or attachments to a peer."""
    slot = found(one(c.db, """SELECT * FROM co_slots WHERE task=? AND version=? AND slot='proposal'""",
                     (p["task"],p["version"])))
    slot_valid(c,slot,goal,parsed(p["plan"]))
    run = current_run(c,slot)
    require(run and run["status"]=="submitted","请等待第一项成果提交，再领取本轮验证。",409)
    run_valid(c,run)
    out = found(one(c.db,"SELECT * FROM co_outputs WHERE run=?",(run["id"],)))
    verify_output(identity(c,run["actor"]),"proposal",run,out,goal,p)
    return dict(id=out["id"],sha=out["sha"])


def stop_dependent(c,p):
    if parsed(p["plan"])["goal"].get("validate_first"):
        c.db.execute("""UPDATE co_runs SET status='cancelled',updated=? WHERE task=? AND version=?
                      AND slot='demo' AND status IN ('running','waiting_input','uncertain')""",
                     (now(),p["task"],p["version"]))


def stopped(c, tid, version, slot):
    return bool(scalar(c.db, """SELECT 1 FROM co_execution_stops
                     WHERE task=? AND version=? AND slot=?""",(tid,version,slot)))


def execution_stopped(c, p, role):
    if stopped(c,p["task"],p["version"],role):
        return True
    return bool(role=="demo" and parsed(p["plan"])["goal"].get("validate_first")
                and stopped(c,p["task"],p["version"],"proposal"))


def remaining_grant(t, slots, role):
    """Only a peer's detachment grants this exception for read-only packet access."""
    return t["state"] == "blocked" and not slots[role]["detached"] and any(
        item["detached"] for other, item in slots.items() if other != role)


def offer(c, work, *, reread=None, reading=False):
    writable()
    need(c, READ + RUN)
    t, p, slots = task_for(c, work.task, revision=work.revision)
    halted = execution_stopped(c,p,work.slot)
    require(reading or not halted, "负责人已停止本项执行，仅可查阅。", 409)
    retained = reading and remaining_grant(t, slots, work.slot)
    require(t["state"] == "active" or retained, "请先核对当前任务状态", 409)
    slot = slots[work.slot]
    require(slot["actor"] == c.uid)
    plan, goal, items, docs = check_plan(c, t, p)
    slot_valid(c, slot, goal, plan)
    task_memory.verify_sections(goal)
    label(work.device)
    require(getattr(goal, work.slot).host == work.host, "工作框架与委派不符", 409)
    reference_only = reading and (retained or halted)
    validates = first_output(c,p,goal) if work.slot=="demo" and goal.validate_first and not reference_only else None
    budget = measured(work.window)
    if reread is not None:
        require(reread["task"] == work.task and reread["slot"] == work.slot and
                reread["device"] == work.device, "只能重读当前领取的内容", 409)
        saved = parsed(reread["receipt"])
        body, receipt = packet(t, p, slot, goal, items, docs, budget, saved["bytes"],validates=validates)
        require(all(saved.get(k) == v for k, v in receipt.items()), "领取时的窗口或依据已变化", 409)
        return t, p, slot, goal, body, saved
    old = current_run(c, slot)
    require(not old or old["status"] in ("released","cancelled"), "已被领取。超时或断开后须先核实原执行端", 409)
    require(halted or target_available(c, work.host, goal.source, work.device), "请选用已有私人目标所在的设备，或申请登记权限",409)
    # Recompute on claim so a racing reservation cannot silently alter the preview.
    spent = expenses(c, t["id"], p["version"])
    minimum = 0 if retained or halted else peer_reserve(c, t, p, plan, goal, work.slot)
    allowance = goal.budget - spent["reserved"] - minimum - work.window.reserve_tokens
    body, receipt = packet(t, p, slot, goal, items, docs, budget, budget.limit if reference_only else allowance,
                           validates=validates,reference_only=reference_only)
    # Bind to the current principal, attempt, client and meter, not to wall-clock time.
    receipt.update(user=c.uid, device=work.device, host=work.host, slot=work.slot,
                   attempt=slot["attempt"]+1, task=work.task, revision=work.revision)
    return t, p, slot, goal, body, receipt


@tool("collab.packet", "预检本人当前委派的材料、纳入和省略清单、摘要与窗口占用。另一项已剥离时仅供查阅，不可执行。")
@control.tracked
def receive(c, work:Work, lease:Lease|None=None, receiver:control.Receiver|None=None):
    run = bound(c, lease, reading=True)[0] if lease else None
    t, p, slot, goal, body, receipt = offer(c, work, reread=run, reading=True)
    outputs = [("proposal",receipt["validates"]["id"])] if receipt.get("validates") else []
    copy = control.task_copy(c, receiver, t, p, "packet", slot=work.slot, device=work.device, run=run,outputs=outputs)
    return dict(copy=copy, text=body, receipt=receipt, proof=digest(dump(receipt)),
                read_only=t["state"]!="active" or execution_stopped(c,p,work.slot),
                expires=goal.expires, current=slot["attempt"])


def expenses(c, tid, version):
    return one(c.db, """SELECT coalesce(sum(reserved),0) reserved,coalesce(sum(used),0) reported,
        count(*) attempts,coalesce(sum(status IN ('running','waiting_input','uncertain')),0) active
        FROM co_runs WHERE task=? AND version=?""", (tid,version))


def make_target(c, work, goal):
    c.need("session.register")
    agent = work.host if work.host != "manual" else "人工交付"
    title = (goal.title + " · " + getattr(goal, work.slot).deliverable)[:140]
    sid = handoffs.create_session(c, title, agent, work.device, key("task_"), "session")
    handoffs.save_version(c, sid, 1, title, "协作接收记录。任务依据留在授权范围内，请在智能体协作中打开。")
    handoffs.remember(c, sid, 1, agent, work.device, None, "handoff")
    return sid


@tool("collab.claim", "核对投影及必保项后，原子领取当前委派。使用客户端生成的独立交接句柄，避免并发重复执行。", True)
def claim(c, work:Work, proof:Hash, projection:Hash,
          pins:Annotated[list[Hash], Field(min_length=1,max_length=4008)], handle:Nonce,
          confirmed:bool, target:Identifier|None=None, receiver:control.Receiver|None=None):
    t, p, slot, goal, _, receipt = offer(c, work)
    require(confirmed and proof == digest(dump(receipt)) and projection == receipt["projection"]
            and pins == receipt["pins"], "回执与实际投影或必保条目不一致，请重新取件", 409)
    spent = expenses(c, t["id"], p["version"])
    require(spent["active"] < goal.parallel, "本轮并行名额已用完", 409)
    reserve = receipt["bytes"] + work.window.reserve_tokens
    require(spent["reserved"] + reserve <= goal.budget, "本轮申请超出任务额度", 409)
    require(spent["attempts"] < 40, "尝试次数达到上限，请创建新修订", 409)
    if target is None:
        target = make_target(c, work, goal)
    session = handoffs.session(c, target, True)
    require(session["kind"] in ("dialog","session") and target != goal.source and not session["published"]
            and session["device"] == work.device and
            (session["agent"] == work.host or work.host == "manual"),
            "请选择此设备上与所派框架一致的私人目标会话", 409)
    receipt["target_epoch"] = epoch(c,target)
    attempt = receipt["attempt"]
    rid = key("cr_")
    stamp = now()
    until = min(goal.expires, stamp + LIFETIME)
    insert(c.db,"co_runs",dict(id=rid,task=t["id"],version=p["version"],slot=work.slot,actor=c.uid,
          attempt=attempt,target=target,target_version=session["latest"],device=work.device,
          channel=c.channel,credential=c.token,handle=digest(handle),packet=projection,receipt=dump(receipt),
          reserved=reserve,status="running",seq=0,lease=until,started=stamp,updated=stamp))
    c.db.execute("UPDATE co_slots SET attempt=? WHERE task=? AND version=? AND slot=?",
                 (attempt,t["id"],p["version"],work.slot))
    update(c.db, "co_tasks", t["id"], dict(updated=stamp))
    control.bind(c,receiver,rid,t,p,work,target)
    event(c, t["id"], p["version"], "claimed", work.slot, attempt=attempt, reserved=reserve)
    return dict(id=rid, attempt=attempt, target=target, lease=until, seq=0, reserved=reserve)


def bound(c, lease, *, reading=False, cancelling=False):
    writable()
    need(c, READ + RUN)
    run = found(one(c.db, "SELECT * FROM co_runs WHERE id=? AND actor=?", (lease.id,c.uid)))
    t, p, slots = task_for(c, run["task"], revision=lease.revision)
    slot = slots[run["slot"]]
    require(run["handle"] == digest(lease.handle) and run["credential"] == c.token
            and run["channel"] == c.channel, "请从领取本轮任务的原设备和账号继续")
    require(run["version"] == p["version"] and slot["actor"] == c.uid
            and slot["attempt"] == run["attempt"] == lease.attempt and lease.seq == run["seq"]+1
            and run["status"] in ("running","waiting_input")
            and (t["state"] == "active" or (cancelling and t["state"] == "blocked")
                 or (reading and remaining_grant(t, slots, run["slot"]))),
            "执行尝试或顺序已变化，请刷新状态", 409)
    # A copy of an older ticket can refresh its sequence but cannot adopt a new model turn.
    last = one(c.db, "SELECT turn,confirmation FROM co_turns WHERE run=? ORDER BY turn DESC LIMIT 1",(lease.id,))
    require((lease.turn, lease.confirmation) == ((last["turn"],last["confirmation"]) if last else (0,None)),
            "执行端的模型启动轮次或确认值已变化，请核实最新草稿",409)
    require(run["lease"] > now(), "本次领取已超时，请先对账再重新领取", 409)
    plan, goal, _, _ = check_plan(c, t, p)
    slot_valid(c, slot, goal, plan)
    run_valid(c, run)
    if goal.validate_first and run["slot"]=="demo" and not cancelling:
        require(parsed(run["receipt"]).get("validates")==first_output(c,p,goal),
                "所核对的成果已经变化，请重新领取验证。",409)
    return run, t, p, goal


class Continuation(Model):
    native: Hash
    previous: Hash
    prompt: Hash
    size: Annotated[int, Field(ge=1,le=65536)]
    window: handoffs.LiveWindow


class Start(Model):
    turn: Annotated[int, Field(ge=1,le=32)]
    confirmation: Hash
    continuation: Continuation | None = None


def start_turn(c, run, t, p, goal, start):
    plan = parsed(p["plan"])
    minimum = peer_reserve(c,t,p,plan,goal,run["slot"])
    host = getattr(goal,run["slot"]).host
    require(host != "manual", "本次选择了人工交付", 409)
    last = one(c.db,"SELECT * FROM co_turns WHERE run=? ORDER BY turn DESC LIMIT 1",(run["id"],))
    require(start.turn == (last["turn"]+1 if last else 1), "本轮已启动或调用顺序不符，请核实原执行端",409)
    pending, extra, session = start.continuation, 0, None
    if start.turn==1:
        require(not pending and start.confirmation==run["packet"], "请确认刚核对的交接材料",409)
    else:
        require(host=="DSH" and pending, "仅可接续同一次 DSH 原生会话",409)
        budget = measured(pending.window)
        require(pending.size <= budget.limit, "补充内容超出当前窗口",409)
        session = pending.native
        require(not last["native"] or last["native"] == session, "接续目标已变化",409)
        expected = digest(dump(dict(run=run["id"],turn=start.turn,projection=run["packet"],
                                    continuation=pending.model_dump())))
        require(start.confirmation == expected, "补充内容、会话或前一轮成果不符",409)
        extra = pending.size + budget.reserve_tokens
        spent = expenses(c,t["id"],p["version"])
        require(spent["reserved"]+minimum+extra <= goal.budget, "接续会挤占任务额度",409)
        update(c.db,"co_runs",run["id"],dict(reserved=run["reserved"]+extra))
    insert(c.db,"co_turns",dict(run=run["id"],turn=start.turn,confirmation=start.confirmation,
                                native=session,reserved=extra,created=now()))
    event(c,t["id"],p["version"],"model_start",run["slot"],attempt=run["attempt"],turn=start.turn,extra=extra)


@tool("collab.signal", "按递增序号续约、等待输入、取消或标记结果待核实。原生启动和接续按轮核对确认值并预留用量。", True)
def signal(c, lease:Lease, status:Literal["running","waiting_input","cancelled","uncertain"],
           start:Start|None=None):
    run, t, p, goal = bound(c, lease, cancelling=status=="cancelled")
    if start is not None:
        require(status=="running", "启动或接续需要运行状态", 422)
        task_memory.verify_sections(goal)
        start_turn(c,run,t,p,goal,start)
    stamp = now()
    until = min(stamp + LIFETIME, p["expires"])
    update(c.db,"co_runs",run["id"],dict(status=status,updated=stamp,lease=until,seq=lease.seq))
    if status != run["status"]:
        event(c,t["id"],p["version"],status,run["slot"],attempt=run["attempt"])
    return dict(id=run["id"],seq=lease.seq,lease=until,status=status)


@tool("collab.release", "负责人核对旧设备执行结果后，停止该尝试并允许新设备领取。已预留的额度不会自动退还。", True, web_only=True)
def release(c, id:Identifier, revision:Revision, slot:Slot, attempt:Revision, reconciled:bool):
    writable()
    t, p, slots = task_for(c, id, owner=True, revision=revision)
    check_plan(c, t, p)
    run = found(current_run(c, slots[slot]))
    require(t["state"] == "active" and run["attempt"] == attempt and run["status"] in ACTIVE,
            "原尝试已变化或已有成果，请检查任务",409)
    require(reconciled, "请先核对旧设备的操作与实际消耗", 422)
    update(c.db,"co_runs",run["id"],dict(status="released", updated=now()))
    event(c,id,revision,"released",slot,attempt=attempt)
    return dict(id=id, slot=slot, status="released")


@tool("collab.stop_run", "负责人只停止本项执行，取消在途尝试并禁止本轮重新领取。保留可查阅的依据及其他项。", True, web_only=True)
def stop_run(c, id:Identifier, revision:Revision, slot:Slot, attempt:Annotated[int,Field(ge=0)], confirmed:bool):
    t, p, slots = task_for(c, id, owner=True, revision=revision)
    item = slots[slot]
    require(confirmed and t["state"] in ("active","blocked") and not p["closed"] and not item["detached"]
            and item["attempt"]==attempt, "任务或执行次数已变化，请重新核对。",409)
    if stopped(c,id,revision,slot):
        return dict(id=id,slot=slot,stopped=True)
    run = current_run(c,item)
    require(not run or run["status"]!="submitted","本项已交付，请另行核对成果权限。",409)
    stamp = now()
    insert(c.db,"co_execution_stops",dict(task=id,version=revision,slot=slot,actor=c.uid,stopped=stamp))
    if run and run["status"] in ACTIVE:
        update(c.db,"co_runs",run["id"],dict(status="cancelled",updated=stamp))
    update(c.db,"co_tasks",id,dict(updated=stamp))
    event(c,id,revision,"execution_stopped",slot,attempt=attempt)
    return dict(id=id,slot=slot,stopped=True)


@tool("collab.cancel_action", "负责人取消已批准但尚未执行的项目操作，保留验收记录和原有阅读权限。", True, web_only=True)
def cancel_action(c,id:Identifier,revision:Revision,action:Identifier,confirmed:bool):
    t, p, _ = task_for(c,id,owner=True,revision=revision)
    require(confirmed and t["state"]=="approved" and not p["closed"],"批准已失效或操作已完成。",409)
    stamp = now()
    result = c.db.execute("""UPDATE co_actions SET state='cancelled',completed=? WHERE task=?
                             AND version=? AND id=? AND state='pending'""",(stamp,id,revision,action))
    require(result.rowcount==1,"没有匹配的待执行操作。",409)
    update(c.db,"co_tasks",id,dict(state="returned",updated=stamp))
    event(c,id,revision,"action_cancelled",action=action)
    return dict(id=id,state="returned",action=action)


class Asset(Model):
    id: Identifier
    version: Revision
    sha: Hash


class Verification(Model):
    id: Identifier
    sha: Hash


class Submission(Model):
    slot: Slot
    target: Identifier
    basis: Hash
    projection: Hash
    pins: Annotated[list[Hash], Field(min_length=1,max_length=4008)]
    native: Hash
    format: Literal["text","markdown","html","csv","code"]
    content: Annotated[RawText, Field(min_length=1, max_length=MAX_OUTPUT)]
    validation: Annotated[str, Field(min_length=1,max_length=2000)]
    validates: Verification | None = None
    files: Annotated[list[Asset], Field(max_length=6)] = []
    used: Use | None = None
    confirmed: bool


def attachment(c, owner, ref):
    """A grant for one immutable file, independent from team publication."""
    c.need("material.download")
    sender = identity(c, owner)
    sender.need("material.download")
    s = handoffs.session(sender, ref.id, True)
    require(s["kind"] == "material" and s["latest"] == ref.version, "成品附件已换版", 409)
    meta = found(materials.meta(sender, ref.id), "成品文件不可用")
    path = materials.path(ref.id, meta["sha"])
    require(meta["sha"] == ref.sha and path.is_file() and path.stat().st_size == meta["size"]
            and digest(path.read_bytes()) == ref.sha, "成品文件已变更或缺失", 409)
    return dict(**ref.model_dump(), filename=meta["filename"], size=meta["size"], epoch=epoch(c,ref.id))


def verify_output(c, role, run, out, goal, p):
    meta = parsed(out["meta"])
    receipt = parsed(run["receipt"])
    last = one(c.db, "SELECT turn,confirmation FROM co_turns WHERE run=? ORDER BY turn DESC LIMIT 1",(run["id"],))
    require((meta.get("turn", 0), meta.get("turn_confirmation")) ==
            ((last["turn"],last["confirmation"]) if last else (0,None)), "模型轮次与成果不符",409)
    require(not out["withdrawn"] and run["status"] == "submitted" and meta["slot"] == role == run["slot"]
            and meta["target"] == run["target"] and meta["actor"] == run["actor"]
            and meta["native"] == run["native"] and meta["run"] == run["id"]
            and meta["projection"] == run["packet"] == receipt["projection"]
            and meta["basis"] == receipt["basis"] == p["basis"] and meta["pins"] == receipt["pins"]
            and digest(dump([meta, out["content"]])) == out["sha"],
            "成果、引用或提交身份已变化", 409)
    if goal.validate_first and role=="demo":
        require(meta.get("validates")==receipt.get("validates")==first_output(c,p,goal),
                "验证记录与当前成果不符。",409)
    for ref in meta["files"]:
        fresh = attachment(c, run["actor"], Asset(**{k:ref[k] for k in ("id","version","sha")}))
        require(fresh == ref, "成品附件的披露范围已变化，请重新确认", 409)
    require(all(s in out["content"] for s in goal.required_terms), "缺少约定的核对文字", 409)
    return meta


def submitted(c, t, p, slots, plan, goal):
    results = []
    for role in SLOTS:
        item = slots[role]
        slot_valid(c, item, goal, plan)
        run = found(current_run(c, item), "尚有任务未领取")
        run_valid(c, run)
        out = found(one(c.db, "SELECT * FROM co_outputs WHERE run=?", (run["id"],)), "两项成果尚未交齐")
        meta = verify_output(c, role, run, out, goal, p)
        results.append(dict(slot=role, actor=run["actor"], run=run["id"], target=meta["target"],
                            attempt=run["attempt"], native=run["native"], id=out["id"], sha=out["sha"]))
    require(len({r["native"] for r in results}) == 2 and len({r["target"] for r in results}) == 2,
            "两份成果需要独立的执行目标", 409)
    return results


@tool("collab.submit", "按受托身份、原生会话摘要和回执提交不可覆盖的成果。附件另行声明。检查通过后仍需独立复核。", True)
def submit(c, lease:Lease, result:Submission):
    run, t, p, goal = bound(c, lease)
    task_memory.verify_sections(goal)
    receipt = parsed(run["receipt"])
    require(result.confirmed, "请确认本次成果和文件可由负责人及独立复核人查阅", 422)
    require(result.slot == run["slot"] and result.target == run["target"]
            and result.basis == p["basis"] and result.projection == run["packet"]
            and result.pins == receipt["pins"], "成果所属角色、投影或必保引用与领取时不符", 409)
    native = scalar(c.db,"SELECT native FROM co_turns WHERE run=? ORDER BY turn DESC LIMIT 1",(run["id"],))
    require(not native or native==result.native, "提交的原生会话与接续记录不符",409)
    require(result.content.strip() and len(result.content.encode()) <= MAX_OUTPUT,
            "成果不能为空或超过 512,000 字节", 422)
    require(result.validation.strip(),"请填写实际验证过程、结果及未核项。",422)
    target = result.validates.model_dump() if result.validates else None
    require(target==receipt.get("validates"),"请核对领取时的第一项成果编号和摘要。",409)
    clean(result.content,result.validation)
    require(all(x in result.content for x in goal.required_terms), "成果中缺少负责人约定的核对文字", 422)
    require(not result.files or goal.files, "本轮未允许文件交付")
    require(len({ref.id for ref in result.files}) == len(result.files), "附件重复", 422)
    files = [attachment(c,c.uid,ref) for ref in result.files]
    require(sum(r["size"] for r in files) <= 32*1024**2, "单次提交的附件合计不得超过 32 MiB", 413)
    meta = result.model_dump(exclude={"content","confirmed","files"})
    if not target:
        meta.pop("validates",None)
    meta.update(files=files, run=run["id"], actor=c.uid, turn=lease.turn, turn_confirmation=lease.confirmation)
    sha = digest(dump([meta, result.content]))
    stamp = now()
    oid = key("out_")
    insert(c.db,"co_outputs",dict(id=oid,run=run["id"],meta=dump(meta),sha=sha,
                                 content=result.content,created=stamp))
    update(c.db,"co_runs",run["id"],dict(status="submitted",seq=lease.seq,used=result.used,
                                        updated=stamp,native=result.native))
    both = scalar(c.db, """SELECT count(*) FROM co_runs r JOIN co_slots s ON s.task=r.task
         AND s.version=r.version AND s.slot=r.slot AND s.attempt=r.attempt
         WHERE r.task=? AND r.version=? AND r.status='submitted' AND s.detached IS NULL""",
                  (t["id"],p["version"])) == 2
    if both:
        # Check the earlier submission again inside the second submission's transaction.
        _, _, live_slots = task_for(c, t["id"], revision=p["version"])
        inspected(identity(c, t["owner"]), t, p, live_slots)
    state = "review" if both else "active"
    update(c.db,"co_tasks",t["id"],dict(state=state,updated=stamp))
    event(c,t["id"],p["version"],"submitted",run["slot"],attempt=run["attempt"],output=oid)
    return dict(id=oid, sha=sha, state=state)


@tool("collab.withdraw", "撤回本人已交付的成果并停止未执行的验收。归档后也可停止本任务中的后续下载。", True, web_only=True)
def withdraw(c, id:Identifier, revision:Revision, slot:Slot, output:Identifier):
    t, p, slots = task_for(c, id, revision=revision)
    require(slots[slot]["actor"]==c.uid)
    run = found(current_run(c,slots[slot]))
    require(c.db.execute("UPDATE co_outputs SET withdrawn=? WHERE id=? AND run=? AND withdrawn IS NULL",
                         (now(),output,run["id"])).rowcount, "成果已变更或撤回",409)
    if t["state"] not in ("archived","returned"):
        update(c.db,"co_tasks",id,dict(state="blocked",updated=now()))
    c.db.execute("UPDATE co_actions SET state='cancelled',completed=? WHERE task=? AND version=? AND state='pending'",
                 (now(),id,revision))
    if slot=="proposal":
        stop_dependent(c,p)
    event(c,id,revision,"withdrawn",slot)
    return dict(id=id,withdrawn=True)


@tool("collab.file", "按本轮、当前角色和成品授权分块读取已核实的附件。", web_only=True)
@control.tracked
def file_part(c, id:Identifier, revision:Revision, slot:Slot, file:Identifier,
              offset:Annotated[int, Field(ge=0, le=33554432)]=0):
    t,p,slots = task_for(c,id,revision=revision)
    plan,goal,_,_ = check_plan(c,t,p)
    row = slots[slot]
    require(c.uid in (t["owner"],row["actor"]) or
            (c.uid==p["reviewer"] and c.can("collab.review") and t["state"] in INSPECTABLE))
    slot_valid(c,row,goal,plan)
    run = found(current_run(c,row))
    run_valid(c,run)
    out = found(one(c.db,"SELECT * FROM co_outputs WHERE run=?",(run["id"],)))
    meta = verify_output(c,slot,run,out,goal,p)
    asset = found(next((x for x in meta["files"] if x["id"]==file),None))
    require(offset<asset["size"],"读取位置超过文件长度",422)
    with materials.path(file,asset["sha"]).open("rb") as handle:
        handle.seek(offset)
        data = handle.read(256*1024)
    pos = offset+len(data)
    control.task_copy(c, None, t, p, "download", slot=slot, outputs=[(slot,out["id"])])
    return dict(id=file, filename=asset["filename"], size=asset["size"], sha=asset["sha"],
                base64=base64.b64encode(data).decode("ascii"), next=pos if pos<asset["size"] else None)


def inspected(c, t, p, slots):
    plan, goal, _, _ = check_plan(c,t,p)
    eligible(identity(c,p["reviewer"]),goal,plan["evidence"],REVIEW)
    eligible(identity(c,t["owner"]),goal,plan["evidence"],MANAGE)
    task_memory.verify_sections(goal)
    outputs = submitted(c,t,p,slots,plan,goal)
    seal = digest(dump([t["id"],t["project"],p["version"],p["basis"],p["reviewer"],outputs]))
    return goal,outputs,seal


@tool("collab.review", "由本轮指定的独立成员对照两份实际成果与原件复核。不能代替负责人验收。", True, web_only=True)
def review(c, id:Identifier, revision:Revision, seal:Hash, passed:bool,
           note:Annotated[RawText,Field(min_length=1,max_length=2000)],
           checked_facts:bool=False, checked_outputs:bool=False):
    writable()
    t,p,slots = task_for(c,id,revision=revision)
    require(c.uid==p["reviewer"] and c.uid!=t["owner"] and all(r["actor"]!=c.uid for r in slots.values()))
    require(t["state"]=="review", "当前未等待复核", 409)
    _,_,expected = inspected(c,t,p,slots)
    require(expected==seal,"复核内容已变化",409)
    require(not passed or (checked_facts and checked_outputs), "请核对纠偏及两份实际交付内容",422)
    require(note.strip(),"请填写有效复核意见。",422)
    clean(note)
    insert(c.db,"co_reviews",dict(task=id,version=revision,reviewer=c.uid,seal=seal,
                                approved=int(passed),note=note,created=now()))
    state = "waiting" if passed else "returned"
    update(c.db,"co_tasks",id,dict(state=state,updated=now()))
    event(c,id,revision,"reviewed" if passed else "review_returned")
    return dict(id=id,state=state)


def approval(c, t, p, slots, stamp):
    require(t["owner"] == c.uid and c.channel == "web")
    need(c, MANAGE)
    goal,outputs,seal = inspected(c,t,p,slots)
    check = found(one(c.db,"SELECT * FROM co_reviews WHERE task=? AND version=?",
                      (t["id"],p["version"])), "尚未完成独立复核")
    require(check["approved"] and check["seal"] == seal and check["reviewer"] == p["reviewer"],
            "复核结果与当前交付不符", 409)
    project = projects.project(c,t["project"])
    action = {"operation":"archive","project":project["id"],"revision":project["revision"],
              "title":project["title"],"before":project["progress"],"before_status":project["status"]}
    if goal.progress is not None:
        c.need("project.progress")
        require(project["status"] != "archived", "归档项目不可更新进度",409)
        status = "completed" if goal.progress==100 else "active"
        day = datetime.fromtimestamp(stamp,timezone(timedelta(hours=8))).date().isoformat()
        action.update(operation="project.progress", progress=goal.progress, status=status, as_of=day)
    payload = dict(task=t["id"],revision=p["version"],owner=c.uid,expires=p["expires"],
                   captured=stamp,scope="仅本次授权，项目进度不含成果正文",action=action,
                   basis=p["basis"],outputs=outputs,seal=seal,review=digest(dump(check)),
                   changes=parsed(p["plan"]).get("changes", []),review_export=goal.review_export)
    return dict(preview=payload, proof=digest(dump(payload)))


@tool("collab.acceptance", "由负责人重新核对版本、独立复核、成果摘要与具体项目变更。本次预览有效期十分钟。", web_only=True)
def acceptance(c, id:Identifier, revision:Revision):
    writable()
    t,p,slots = task_for(c,id,owner=True,revision=revision)
    require(t["state"]=="waiting","当前未等待负责人验收",409)
    return approval(c,t,p,slots,now())


@tool("collab.decide", "网页负责人针对已看过的验收预览同意或退回。同意只创建一条待执行操作，退回不会改动项目。",True,web_only=True)
def decide(c, id:Identifier, revision:Revision, captured:Annotated[int, Field(gt=0, lt=10**11)], proof:Hash,
           approve:bool, note:Title, confirmed:bool):
    writable()
    t,p,slots = task_for(c,id,owner=True,revision=revision)
    require(t["state"]=="waiting", "该轮已处理或未等待验收",409)
    require(confirmed and 0<=now()-captured<=600,"请核对十分钟内的最新验收预览",409)
    preview = approval(c,t,p,slots,captured)
    require(preview["proof"]==proof, "验收预览已失效，请重新核对",409)
    clean(note)
    insert(c.db,"co_decisions",dict(task=id,version=revision,actor=c.uid,proof=proof,
                                   approved=int(approve),note=note,created=now()))
    state = "approved" if approve else "returned"
    action = None
    if approve:
        action = key("act_")
        insert(c.db,"co_actions",dict(id=action,task=id,version=revision,state="pending",
                                      preview=dump(preview["preview"]),created=now()))
    update(c.db,"co_tasks",id,dict(state=state,updated=now()))
    event(c,id,revision,state,action=action)
    return dict(id=id,state=state,action=action)


@tool("collab.execute", "负责人执行先前已批准的本地归档操作。重新核验同一来源、项目修订和交付集合，重复调用仅返回原回执。",True,web_only=True)
def execute(c, id:Identifier, revision:Revision, action:Identifier, proof:Hash, confirmed:bool):
    writable()
    t,p,slots = task_for(c,id,owner=True,revision=revision)
    pending = found(one(c.db,"SELECT * FROM co_actions WHERE task=? AND version=? AND id=?",
                        (id,revision,action)))
    decision = found(one(c.db,"SELECT * FROM co_decisions WHERE task=? AND version=?", (id,revision)))
    require(confirmed and decision["actor"]==c.uid and decision["approved"] and decision["proof"]==proof,
            "请确认已批准的确切操作",409)
    if pending["state"] == "done":
        return parsed(pending["result"])
    require(t["state"]=="approved" and pending["state"]=="pending", "本次批准不再有效",409)
    old = parsed(pending["preview"])
    snapshot = approval(c,t,p,slots,old["captured"])
    require(snapshot["proof"] == proof and snapshot["preview"]==old,
            "项目进度或材料已变化。请核对项目，建立新修订后重新验收",409)
    op = old["action"]
    require(c.db.in_transaction and now()<p["expires"], "授权已过期或写入事务未开启",409)
    changed = c.db.execute("UPDATE co_actions SET state='executing' WHERE id=? AND state='pending'",(action,))
    require(changed.rowcount==1, "当前操作已被处理",409)
    project_version = op["revision"]
    if op["operation"]=="project.progress":
        # Runs under the same BEGIN IMMEDIATE transaction as the receipt and archive.
        fields = dict(id=op["project"], revision=op["revision"], status=op["status"],
                      progress=op["progress"], as_of=op["as_of"])
        from .core import dispatch
        project_version = dispatch(c,"project.progress",fields)["revision"]
    result = dict(id=id,revision=revision,state="archived",action=action,seal=old["seal"],
                  project_revision=project_version,completed=now())
    update(c.db,"co_actions",action,dict(state="done",completed=now(),result=dump(result)))
    update(c.db,"co_tasks",id,dict(state="archived",updated=now()))
    event(c,id,revision,"archived",action=action,project_revision=project_version)
    return result
