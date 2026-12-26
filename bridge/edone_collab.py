"""Local handoff companion: preview, claim, optionally draft, verify, explicitly submit.

The server never specifies paths or executable arguments. No outbound model
request happens without an explicit run command and an approved packet digest.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time

if __package__:
    from . import edone_bridge as bridge, edone_native as native, edone_visible as visible
    from . import edone_window as windowing
else:
    import edone_bridge as bridge, edone_native as native, edone_visible as visible
    import edone_window as windowing

ensure, sha, compact = bridge.ensure, bridge.sha, bridge.compact
SLOTS = ("proposal", "demo")
LIVE = {"running", "waiting_input"}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",",":"), sort_keys=True, allow_nan=False)


def check_packet(bundle, work, actor, basis, *, replay=False):
    record, raw = bundle["receipt"], bundle["text"]
    ensure(sha(canonical(record)) == bundle["proof"] and sha(raw) == record["projection"],
           "收到的交接包摘要与服务端回执不一致。")
    data = json.loads(raw, object_pairs_hook=visible.unique)
    ensure(all(data[k] == record[k] == work[k] for k in ("task","revision","slot","host")) and
           record["basis"] == data["basis"] == basis and record["user"] == actor and
           record["device"] == work["device"], "交接包的人员、设备、角色或依据不符。")
    meter = windowing.Budget.read(work["window"])
    ensure(record["meter"] == meter.info() and len(raw.encode()) == record["bytes"] <= meter.limit and
           len(native.PREFIX.encode()) <= windowing.GUARD, "窗口记录或实际交付字节不符。")
    events, refs = data["events"], data["knowledge"]
    order = [e["seq"] for e in events]
    ensure(order and order == sorted(set(order)) == record["included"] and
           not set(order).intersection(record["omitted"]) and
           all(link["by"] in order and link["previous"] in order for link in data["corrections"]),
           "所交接的原话与纠偏引用不完整。")
    pins = [sha(row["text"]) for row in events+refs]
    ensure(record["pins"] == pins and all(sha(row["text"]) == row["sha"] for row in refs),
           "知识原文或会话片段与回执不一致。")
    ensure((record["attempt"] == bundle["current"]) if replay else
           (record["attempt"] == bundle["current"]+1), "尝试次数不符。")
    if data.get("validate_first") and work["slot"]=="demo":
        target=data.get("validates") or {}
        ensure(target==record.get("validates") and re.fullmatch(r"out_[a-f0-9]{20}",target.get("id",""))
               and re.fullmatch(r"[0-9a-f]{64}",target.get("sha","")),"所验证的成果与回执不符。")
    if data.get("memory"):
        memory=data["memory"]
        expected=f"{work['task']}_{work['revision']}_{work['slot']}"
        ensure(memory["id"]==expected and memory["parts"] and
               all(sha(p["text"])==p["sha"] for p in memory["pins"]) and
               all(p["uri"]==f"edone://memory/{expected}/{memory['head']}/{p['part']}/{p['sha']}"
                   for p in memory["parts"]),"文件记忆的角色、常驻要求或段落地址不符。")
    return data


def folder(ticket, new=False):
    ensure(re.fullmatch(r"[a-f0-9]{24}",ticket), "本机交接编号无效。")
    base = bridge.root_dir()/"collaboration"
    ensure(not base.is_symlink(), "协作目录不能指向其他位置。")
    base.mkdir(mode=0o700, exist_ok=True)
    directory = base/ticket
    if new:
        directory.mkdir(mode=0o700)
    ensure(directory.is_dir() and not directory.is_symlink() and directory.resolve().parent == base.resolve(),
           "未找到相应的本机交接目录。")
    if os.name != "nt":
        for path in (base, directory):
            ensure(path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077,
                   "本机交接目录应只允许本人访问。")
    return directory


@contextmanager
def exclusive(directory):
    """A local process lock is released by the OS even on an unexpected exit."""
    filename = directory/"pending.lock"
    ensure(not filename.is_symlink(), "锁文件不能指向其他位置。")
    with filename.open("a+b") as f:
        if not f.tell():
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise bridge.BridgeError("本机已有命令处理这次交接，请先核实原进程。") from None
        yield


class Desk:
    def __init__(self, client):
        self.client = client

    def call(self, name, **args):
        return self.client.call("collab."+name, **args)

    def plan(self, task, slot, device, *, target=None, meter=None, window=None):
        ensure(slot in SLOTS, "请选择 proposal 或 demo。")
        info = self.call("get", id=task)
        caps = self.call("capabilities", project=info["project"],task=task)
        ensure(caps.get("managed"), "此接力端需要 context.pending 和 context.receipt。请先更新本机授权。")
        job = next((v for v in info["slots"] if v["slot"] == slot), None)
        ensure(info["effective"]=="active" and caps["ready"] and job and job["mine"] and not job.get("issue") and
               not job.get("stopped") and
               job["actor"] == caps["subject"] and job["status"] in ("released","cancelled","offered"),
               "当前账号没有可领取的这项委派，或设备权限不完整。")
        ensure(target or caps.get("register"), "需要选择已有目标会话或开通登记权限。")
        host = job["host"]
        if host == "manual":
            budget = windowing.Budget(351024, 0, 512)
        elif meter:
            ensure(not window, "窗口文件与手动读数只能选一种。")
            budget = windowing.Host(target or task+"."+slot, meter).read()
        else:
            ensure(window is not None, "请提供本轮宿主实测窗口、已用量或新鲜的窗口文件。")
            budget = windowing.Budget.read(window)
        work = dict(task=task, revision=info["revision"], slot=slot, host=host,
                    device=device, window=vars(budget))
        ticket = secrets.token_hex(12)
        directory = folder(ticket, new=True)
        sink = bridge.receiver_id(directory)
        packet = self.call("packet", work=work, receiver=sink)
        projection=check_packet(packet, work, caps["subject"], info["basis"])
        ensure(packet.get("copy",{}).get("managed") and not packet.get("read_only"), "接收端无法确认撤回通道，未保存交接内容。")
        state = dict(ticket=ticket, phase="preview", copy=packet.get("copy"), work=work,
                     actor=job["actor"], project=info["project"],
                     receipt=packet["receipt"], proof=packet["proof"], target=target,
                     expires=packet["expires"], handle=secrets.token_urlsafe(32), basis=info["basis"])
        bridge.atomic(directory/"state.json", compact(state))
        self.load(ticket)
        try:
            self.check_control()
            bridge.atomic(directory/"packet.json", packet["text"])
            self.check_control()
        except (OSError,bridge.BridgeError) as exc:
            (directory/"packet.json").unlink(missing_ok=True)
            raise bridge.BridgeError(f"预览中止，未交付正文。可用 removals {ticket} 重新核对本机状态。") from exc
        return dict(ticket=ticket, stage="preview", file=str(directory/"packet.json"),
                    managed=bool(sink), validates=packet["receipt"].get("validates"),
                    memory_ref=(projection.get("memory") or {}).get("id"),
                    project=info["project"], actor=job["actor"], host=host, expires=packet["expires"],
                    review_export=info.get("review_export", False), scope=json.loads(packet["text"])["scope"],
                    **{k:packet["receipt"][k] for k in ("projection","bytes","included","omitted","basis","attempt")})

    def load(self, ticket):
        self.home = folder(ticket)
        self.state = json.loads(bridge.literal_file(self.home/"state.json"))
        s = self.state
        ensure(s["ticket"] == ticket and sha(canonical(s["receipt"])) == s["proof"],
               "本机记录与原回执不符，请先核实。")
        return self

    def save(self, **fields):
        ensure(not (self.home/"REMOVAL.md").exists() or fields.get("phase")=="removed",
               "REMOVE_CONTEXT · 旧会话已冻结，不得继续写入。")
        self.state.update(fields)
        bridge.atomic(self.home/"state.json", compact(self.state))

    def receiver(self):
        if not (self.state.get("copy") or {}).get("managed"):
            return None
        ensure((self.home/".receiver").is_file(),"接收端标识缺失，停止使用旧包。")
        return bridge.receiver_id(self.home)

    def clear_copy(self, command):
        # This ticket contains a single grant. Never follow paths from the provider or the request.
        removed = 0
        for path in self.home.iterdir():
            if not re.fullmatch(r"packet\.json|meter\.json|(?:draft|held)-[0-9]+\.txt", path.name):
                continue
            ensure(not path.is_symlink() and path.is_file() and path.resolve().parent==self.home.resolve(),
                   "受管文件路径异常，已冻结。")
            path.unlink()
            removed += 1
        for field in ("native","engine","draft","content_sha","turn_confirmation","handle"):
            self.state.pop(field,None)
        self.save(phase="removed", command=command["id"],reason=command.get("reason"))
        # Never reopen the ticket's isolated native profile, including provider-managed history.
        return removed, "external_history"

    def check_control(self, *, polling=False, report=False):
        marker = self.home/"REMOVAL.md"
        receiver = self.receiver()
        if receiver:
            commands = bridge.removal_batch(self.client,receiver)
            for cmd in commands:
                w = self.state["work"]
                ensure(cmd["kind"]=="packet" and cmd["id"]==self.state["copy"]["id"] and
                       (cmd["ref"],cmd["slot"],cmd["version"])==(w["task"],w["slot"],w["revision"]),
                       "接收端指令与本次委派不符，停止执行。")
                bridge.atomic(marker, cmd["instruction"]+"\n")
            if commands and not polling:
                bridge.apply_removals(self.client,receiver,commands,self.clear_copy)
        frozen = marker.exists() or self.state.get("phase")=="removed"
        if report:
            return dict(ticket=self.state["ticket"], managed=bool(receiver), removed=frozen,
                        instruction=bridge.literal_file(marker) if marker.exists() else None)
        ensure(not frozen, "REMOVE_CONTEXT · 委派已失效。停止执行并移除原文及派生内容，禁止恢复旧会话。")

    def original(self):
        ensure(not (self.home/"REMOVAL.md").exists(),"REMOVE_CONTEXT · 此交接包已失效。")
        raw = bridge.literal_file(self.home/"packet.json")
        ensure(sha(raw) == self.state["receipt"]["projection"], "本地交接文件已变化，请联系负责人。")
        return raw

    def reconcile(self, *, writing=False, stopping=False, cancelling=False):
        removal = self.check_control(report=not writing)
        s = self.state
        w = s["work"]
        if removal and removal["removed"]:
            # Reconciliation still reports a released attempt without loading its old payload or handle.
            state = s.get("reason") if s.get("reason") in ("released","cancelled") else "removed"
            return dict(**removal,local="removed",task=w["task"],revision=w["revision"],bound=False,
                        attempt=s["receipt"]["attempt"],status=state,notice=removal["instruction"])
        info = self.call("get", id=w["task"], handles={w["slot"]:s["handle"]})
        live = next((v for v in info["slots"] if v["slot"] == w["slot"]), None)
        ensure(info["revision"] == w["revision"] and info["basis"] == s["basis"] and
               live and live["mine"] and live["actor"] == s["actor"] and not live.get("issue")
               and not live["detached"], "成员、依据或委派已变化，停止本机操作。")
        if live.get("resumable"):
            ensure(live["attempt"] == s["receipt"]["attempt"] and live["device"] == w["device"]
                   and live["receipt"]["projection"] == s["receipt"]["projection"]
                   and (not s.get("run") or live["run"] == s["run"]["id"]),
                   "当前领取实例与本机保存的尝试不一致。")
            state = dict(run=dict(id=live["run"], attempt=live["attempt"], seq=live["seq"],
                                  lease=live["lease"], target=live["target"]))
            if live["status"] == "submitted":
                state.update(phase="submitted", output=live["output"], sha=live["sha"])
            elif s["phase"] in ("claiming","preview"):
                state["phase"] = "claimed"
            elif (s["phase"]=="unverified" and live["status"] in LIVE and not live.get("expired")
                  and info["enabled"] and info["effective"]=="active"):
                path = self.home/("draft-"+str(s["turn"])+".txt")
                held = self.home/("held-"+str(s["turn"])+".txt")
                if held.exists():
                    ensure(sha(bridge.literal_file(held,native.MAX_REPLY))==s["content_sha"],
                           "隔离草稿与本机记录不符。")
                    held.replace(path)
                ensure(sha(bridge.literal_file(path,native.MAX_REPLY))==s["content_sha"],
                       "断线后的本机待核对副本已变化，请核对原始文件。")
                state["phase"]="draft"
            self.save(**state)
        if writing:
            ensure(live.get("resumable") and live["status"] in LIVE and not live.get("expired") and
                   (info["state"]=="active" or (cancelling and info["state"]=="blocked")) and
                   info["enabled"] and (stopping or info["effective"]=="active"),
                   "本次领取已失效或需要负责人核实。不会自动重新执行。")
        notice = None
        if live.get("resumable") and live.get("turn",0) != s.get("turn",0):
            notice = "服务端登记轮次与本机完成轮次不同。请核实原执行端、费用和草稿，再由负责人释放。不要重发。"
        return dict(ticket=s["ticket"], local=s["phase"], task=w["task"], revision=w["revision"],notice=notice,
                    attempt=live["attempt"], status=live["status"], expired=live.get("expired", False),
                    bound=bool(live.get("resumable")), expires=info["expires"], lease=live.get("lease"),
                    output=live.get("output"), sha=live.get("sha"), content_sha=s.get("content_sha"),
                    turn=s.get("turn",0), server_turn=live.get("turn",0), effective=info["effective"])

    def lease(self):
        r = self.state["run"]
        return dict(id=r["id"], revision=self.state["work"]["revision"], attempt=r["attempt"],
                    handle=self.state["handle"], seq=r["seq"]+1, turn=self.state.get("pending_turn",0),
                    confirmation=self.state.get("turn_confirmation"))

    def claim(self, approved):
        self.check_control()
        s = self.state
        ensure(s["phase"] in ("preview","claiming"), "这一份预检已经使用。")
        raw = self.original()
        ensure(approved == sha(raw), "请核对材料后传入原始的完整 projection。")
        status = self.reconcile()
        ensure(not status.get("removed"),"REMOVE_CONTEXT · 旧委派已冻结。")
        if status["bound"]:
            return status
        ensure(status["status"] in ("released","cancelled","offered") and
               status["attempt"]+1 == s["receipt"]["attempt"], "本轮已由其他设备领取。")
        self.save(phase="claiming")
        receiver = self.receiver()
        run = self.call("claim", work=s["work"], proof=s["proof"], projection=approved,
                        **({"receiver":receiver} if receiver else {}),
                        pins=s["receipt"]["pins"], handle=s["handle"], confirmed=True, target=s["target"])
        self.save(phase="claimed", run=run)
        return self.reconcile()

    def signal(self, status):
        self.reconcile(writing=True,stopping=status in ("cancelled","uncertain"),cancelling=status=="cancelled")
        ensure(status in (*LIVE, "cancelled","uncertain"), "执行状态无效。")
        if self.state["phase"] == "starting":
            ensure(status in ("uncertain","cancelled"), "请先核实中断的模型请求。")
        self.call("signal", lease=self.lease(), status=status)
        if status=="cancelled" and self.receiver():
            return dict(self.check_control(report=True),status=status)
        return self.reconcile(writing=status in LIVE)

    def reread(self):
        self.reconcile(writing=True)
        s = self.state
        receiver = self.receiver()
        packet = self.call("packet", work=s["work"], lease=self.lease(),
                           **({"receiver":receiver} if receiver else {}))
        data = check_packet(packet, s["work"], s["actor"], s["basis"], replay=True)
        ensure(packet["text"] == self.original(), "服务端材料已变化。")
        return data

    def meter(self, window):
        s = self.state
        self.reconcile(writing=True)
        ensure(s["phase"]=="draft" and s["work"]["host"]=="DSH", "当前没有可接续的 DSH 原生会话。")
        budget = windowing.Budget.read(window)
        path = self.home/"meter.json"
        bridge.atomic(path, compact(dict(target=s["native"],updated=time.time(),**vars(budget))))
        return dict(meter=str(path), available_bytes=budget.limit, native_sha=sha(s["native"]))

    def continuation(self, followup, meter):
        self.check_control()
        s = self.state
        ensure(s["phase"]=="draft" and s["work"]["host"]=="DSH" and s.get("native"),
               "请先完成第一次 DSH 调用，其他框架目前只支持新建会话。")
        ensure(meter and followup, "接续需要当前 DSH 会话的实测窗口和补充稿。")
        budget = windowing.Host(s["native"], meter).read()
        prompt = bridge.literal_file(followup, 65536)
        size = len(prompt.encode())
        ensure(prompt.strip() and size <= budget.limit, "补充内容为空或当前会话容量不足。")
        last = bridge.literal_file(self.home/("draft-"+str(s["turn"])+".txt"),native.MAX_REPLY)
        ensure(sha(last)==s["content_sha"], "原生草稿已变化，请保留原件，使用新文件编辑。")
        details = dict(native=sha(s["native"]),previous=s["content_sha"],prompt=sha(prompt),
                       size=size,window=vars(budget))
        turn = s["turn"]+1
        approval = sha(canonical(dict(run=s["run"]["id"],turn=turn,projection=s["receipt"]["projection"],
                                      continuation=details)))
        return prompt,dict(turn=turn,confirmation=approval,continuation=details)

    def draft(self, approved, *, allow_model, binary=None, node=None, followup=None, engine=None, meter=None):
        s = self.state
        ensure(self.receiver(), "旧交接缺少移除通道，请重新授权并使用新工作区。")
        ensure(allow_model, "请核对交接范围、服务方和费用并明确允许模型处理。")
        ensure(s["phase"] == ("draft" if followup else "claimed"), "不能重复启动或重发结果未明的请求。")
        host = s["work"]["host"]
        ensure(host in native.PROFILES and (not followup or host=="DSH"), "此方式不支持自动启动或恢复。")
        self.reread()
        runner = engine or native.Native(host, self.home/"native", binary=binary, node=node)
        capability = runner.check()
        ensure(capability["host"] == host and capability["credential"], "委派框架不符或没有对应的服务凭证。")
        resume = None
        if followup:
            ensure(capability == s["engine"], "工作目录、客户端或执行方式已变化。")
            prompt, start = self.continuation(followup, meter)
            resume = s["native"]
        else:
            prompt = native.PREFIX + self.original()
            start = dict(turn=1,confirmation=s["receipt"]["projection"])
        ensure(approved == start["confirmation"], "当前的会话、轮次和材料与确认值不符，请重新核对。")
        # Reserve this invocation before crossing the provider boundary. A stale
        # copy of the local ticket must never start the same turn a second time.
        self.call("signal", lease=self.lease(), status="running", start=start)
        self.save(phase="starting", engine=capability, pending_turn=start["turn"],
                  turn_confirmation=start["confirmation"])
        current = self.reconcile(writing=True)
        ensure(current["status"]=="running" and current["local"]=="starting",
               "执行已经停止，不能启动模型。")
        if isinstance(runner,native.Native) and self.receiver():
            runner.guard = lambda: self.check_control(polling=True)
        try:
            try:
                answer = runner.launch(prompt, resume=resume)
            except BaseException:
                # A stopped process can no longer write to this ticket.
                self.check_control()
                raise
            ensure(not resume or resume == answer["native"], "本机未能恢复同一个 DSH 会话。")
            # An uncertain response is isolated until a fresh lease check promotes it.
            number = start["turn"]
            filename = "draft-"+str(number)+".txt"
            bridge.atomic(self.home/("held-"+str(number)+".txt"), answer["text"])
            used = answer.get("reported")
            if used is not None and number>1:
                used = used+s["used"] if s.get("used") is not None else None
            self.save(phase="unverified", turn=number, draft=filename, native=answer["native"],
                      used=used, content_sha=sha(answer["text"]))
        except BaseException:
            # Never retry the paid call after a timeout or a dropped response.
            try:
                self.signal("uncertain")
            except Exception:
                pass
            raise
        current = self.reconcile(writing=True)
        ensure(current["local"]=="draft", "本机已保留待核对稿。请用 status 检查执行权限。")
        return dict(file=str(self.home/filename), content_sha=s["content_sha"], native_sha=sha(s["native"]),
                    used=used, submitted=False, shortened_skills=answer.get("shortened_skills", False))

    def inspect(self, filename=None):
        s = self.state
        self.reread()
        ensure(s["phase"] in ("claimed", "draft", "submitting"), "当前没有可供提交的成果。")
        if not filename:
            ensure(s.get("turn") and s.get("draft") == "draft-"+str(s["turn"])+".txt",
                   "手工提交请明确选择一个文字成品文件。")
            filename = self.home/s["draft"]
        content = bridge.literal_file(filename, native.MAX_REPLY)
        ensure(content.strip() and len(content.encode()) <= native.MAX_REPLY, "成品内容为空或过大。")
        missing = [i+1 for i, term in enumerate(json.loads(self.original())["required_terms"])
                   if term not in content]
        return content, dict(content_sha=sha(content), bytes=len(content.encode()), missing_terms=missing,
                             task=s["work"]["task"], slot=s["work"]["slot"], basis=s["basis"],
                             validates=s["receipt"].get("validates"),
                             review_export=json.loads(self.original()).get("review_export", False))

    def submit(self, approved, validation, *, filename=None, native_id=None, fmt="markdown", used=None,
               validated_sha=None):
        s = self.state
        content, info = self.inspect(filename)
        ensure(not info["missing_terms"] and approved == info["content_sha"],
               "请补齐指定原文，检查文件并确认完整的 content_sha。")
        ensure(isinstance(validation, str) and validation.strip(), "请说明验证方法和结果。")
        ensure(not native_id or not s.get("native") or native_id == s["native"], "原生编号与执行记录不符。")
        sid = s.get("native") or native_id
        if s["work"]["host"] == "manual":
            sid = s["run"]["target"]
        ensure(isinstance(sid,str) and sid.strip(), "请提供实际的原生会话编号。")
        payload = dict(slot=s["work"]["slot"], target=s["run"]["target"], basis=s["basis"],
                       projection=s["receipt"]["projection"], pins=s["receipt"]["pins"], native=sha(sid.strip()),
                       format=fmt, content=content, validation=validation, confirmed=True,
                       used=s.get("used") if used is None else used)
        target=info.get("validates")
        if target:
            ensure(validated_sha==target["sha"],"请实测本轮成果，核对并用 --validated-sha 确认完整的第一项成果摘要。")
            payload["validates"]=target
        else:
            ensure(not validated_sha,"此项未关联其他成果，请核对委派。")
        self.save(phase="submitting", submission=sha(canonical(payload)))
        saved = self.call("submit", lease=self.lease(), result=payload)
        self.save(phase="submitted", output=saved["id"], sha=saved["sha"])
        return saved


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile", help="按本机 OAuth 授权名称连接，否则使用本人的 EDONE_MCP_TOKEN")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("removals", help="只处理这个本机接收端的撤回指令，可在任务失效后使用").add_argument("ticket")
    prepare = sub.add_parser("prepare", help="仅在本机生成可审阅的可见文字稿")
    prepare.add_argument("source", type=Path)
    prepare.add_argument("--out", type=Path, required=True)
    prepare.add_argument("--correction", action="append", type=int, default=[], help="第几次用户输入是纠偏，可重复")
    show = sub.add_parser("list", help="列出本人可见任务")
    show.add_argument("--project")
    show.add_argument("--offset", type=int, default=0)
    sub.add_parser("get", help="仅查状态和元数据").add_argument("task")
    sub.add_parser("capabilities", help="核实当前身份对项目的能力").add_argument("project")
    sub.add_parser("probe", help="只检查指定的客户端").add_argument("host", choices=native.PROFILES)
    pr = sub.add_parser("preview", help="预检材料并生成本机审阅文件")
    pr.add_argument("task")
    pr.add_argument("slot", choices=SLOTS)
    pr.add_argument("--device", required=True)
    pr.add_argument("--target")
    pr.add_argument("--meter", type=Path)
    pr.add_argument("--window-tokens", type=int)
    pr.add_argument("--used-tokens", type=int)
    pr.add_argument("--reserve-tokens", type=int, default=2048)
    for name, hint in [("meter","记录原生会话实测容量"),("preview-resume","预检补充稿和前一轮成果"),
                       ("claim","按预检摘要领取"), ("status","与服务端核对执行状态"),
                       ("signal","继续、等待、停止或标为不确定"), ("run","在隔离目录显式启动一次模型请求"),
                       ("resume","仅接续本次 DSH 会话"), ("inspect","检查待交付成品摘要"),
                       ("submit","按成品摘要提交，等待独立复核")]:
        sub.add_parser(name, help=hint).add_argument("ticket")
    for name in ("claim","run","resume","submit"):
        sub.choices[name].add_argument("--confirm", required=True, help="初次领取或执行提供 projection，接续提供 confirmation，提交提供 content_sha")
    for name in ("probe","run","resume"):
        cmd = sub.choices[name]
        cmd.add_argument("--binary", help="可信客户端程序或 JS 入口的绝对路径")
        cmd.add_argument("--node", help="运行 JS 入口的 Node 绝对路径")
        if name != "probe":
            cmd.add_argument("--allow-model", action="store_true", required=True,
                             help="确认本机客户端与第三方服务获准处理该内容并可能产生费用")
    sub.choices["meter"].add_argument("--window-tokens",type=int,required=True)
    sub.choices["meter"].add_argument("--used-tokens",type=int,required=True)
    sub.choices["meter"].add_argument("--reserve-tokens",type=int,default=2048)
    for op in ("resume","preview-resume"):
        sub.choices[op].add_argument("--followup", type=Path, required=True)
        sub.choices[op].add_argument("--meter", type=Path, required=True)
    sub.choices["signal"].add_argument("status", choices=sorted([*LIVE,"uncertain","cancelled"]))
    for name in ("inspect","submit"):
        sub.choices[name].add_argument("--file", type=Path)
    deliver = sub.choices["submit"]
    deliver.add_argument("--native-id", help="手动使用宿主时的实际会话编号，只上传摘要")
    deliver.add_argument("--validation", required=True)
    deliver.add_argument("--validated-sha", help="关联验证时填写本人实际核对的第一项成果完整摘要")
    deliver.add_argument("--format", choices=("markdown","text","html","code","csv"), default="markdown")
    deliver.add_argument("--used", type=int)
    return p


def execute(args, client=None):
    op = args.cmd
    if op == "prepare":
        return visible.prepare(args.source, args.out, args.correction)
    if op == "probe":
        with tempfile.TemporaryDirectory(prefix="edone-check-") as location:
            return native.Native(args.host, Path(location).resolve(), binary=args.binary, node=args.node).check()
    if client is None:
        vault = bridge.oauth.Vault(args.profile) if args.profile else None
        client = bridge.Client(vault)
    desk = Desk(client)
    if op=="list":
        return desk.call("list",project=args.project,offset=args.offset)
    if op=="capabilities":
        return desk.call(op, project=args.project)
    if op=="get":
        return desk.call(op,id=args.task)
    if op=="preview":
        window = None
        if args.window_tokens is not None or args.used_tokens is not None:
            window = dict(window_tokens=args.window_tokens, used_tokens=args.used_tokens, reserve_tokens=args.reserve_tokens)
        return desk.plan(args.task, args.slot, args.device, target=args.target, meter=args.meter, window=window)
    with exclusive(folder(args.ticket)):
        desk.load(args.ticket)
        if op=="removals":
            return desk.check_control(report=True)
        desk.check_control()
        if op=="status":
            return desk.reconcile()
        if op=="claim":
            return desk.claim(args.confirm)
        if op=="signal":
            return desk.signal(args.status)
        if op=="meter":
            return desk.meter(dict(window_tokens=args.window_tokens,used_tokens=args.used_tokens,
                                   reserve_tokens=args.reserve_tokens))
        if op=="preview-resume":
            desk.reread()
            return desk.continuation(args.followup,args.meter)[1]
        if op in ("run","resume"):
            return desk.draft(args.confirm, allow_model=args.allow_model, binary=args.binary, node=args.node,
                              followup=getattr(args,"followup",None), meter=getattr(args,"meter",None))
        if op=="inspect":
            return desk.inspect(args.file)[1]
        return desk.submit(args.confirm,args.validation,filename=args.file,native_id=args.native_id,
                           fmt=args.format,used=args.used,validated_sha=args.validated_sha)


def main():
    try:
        bridge.out(execute(options().parse_args()))
    except (bridge.BridgeError, visible.history.HistoryError, windowing.WindowError, bridge.oauth.LoginError) as exc:
        print(str(exc)[:440], file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        print("无法核对输入、文件或执行结果。请先用 status 检查原任务，切勿盲目重试。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
