"""End-to-end collaboration through the same registered tools as Web and MCP."""
import base64
import concurrent.futures
import json
from threading import Barrier
from contextlib import contextmanager

import pytest

from conftest import C, call
from server.app import app
from server import access, auth, materials


def co(user, name, **args):
    return call(user, "collab."+name, **args)


@contextmanager
def denied(status=None, match=None):
    with pytest.raises(C.Problem, match=match) as err:
        yield
    assert err.value.status < 500
    if status:
        assert err.value.status == status


def member(c, suffix):
    person=dict(c.user, id="co_"+C.digest(suffix)[:12], name=suffix, role="member", ding="co-"+suffix)
    C.insert(c.db,"users",person)
    return C.Context(c.db, person)


def source(owner):
    return dict(title="访谈", device="咨询电脑", host="DSH", source_key=C.digest("fixture-dsh"),
                events=[dict(kind="user",text="按发货日考核"),dict(kind="assistant",text="首稿"*5000),
                        dict(kind="correction",text="更正，必须足量签收"),dict(kind="decision",text="部分签收列待核"),
                        dict(kind="failure",text="按发货日会把拆单误算为完成")],confirmed=True)


def add_doc(owner, i):
    text = f"项目方法第 {i} 项"
    sid = "kd_"+str(i)
    C.insert(owner.db, "kb_contributions", dict(id=sid,owner=owner.uid,sha=C.digest(text),
        filename="case.md",size=len(text.encode()),agent="人工",device="测试",created=C.now(),updated=C.now(),
        stage="team",meta=C.dump(dict(title=text,category="方法论",version="1",source="测试")),
        chars=len(text),sections=1,excerpt=text))
    C.insert(owner.db,"kb_sections",dict(doc=sid,part=1,content=text,label=text,first_line=1,last_line=1))
    return dict(id=sid,part=1)


class Case:
    def __init__(self, users):
        self.owner, self.writer, self.reviewer = users
        self.builder = member(self.owner, "开发")
        self.other = member(self.owner, "旁观")
        self.actors = {"proposal":self.writer,"demo":self.builder}
        self.project = call(self.owner,"project.create",title="签收核对",progress=0)["id"]
        co(self.owner,"configure",project=self.project,lead=self.owner.uid,enabled=True,generation=0,confirmed=True)
        self.original = source(self.owner)
        self.src = co(self.owner,"capture",**self.original)
        self.goal = dict(project=self.project,title="改进交付",purpose="只用于订单复核",
            source=self.src["id"],version=1,sha=self.src["sha"],include=[2],
            corrections=[dict(by=3,previous=1,resolution="以足量签收为准")],
            knowledge=[add_doc(self.owner,1),add_doc(self.owner,2)],
            proposal=dict(actor=self.writer.uid,host="Claude Code",deliverable="客户方案"),
            demo=dict(actor=self.builder.uid,host="Codex",deliverable="业务演示"),
            reviewer=self.reviewer.uid,expires=C.now()+3600,progress=90,required_terms=["MX-02","待核"])
        self.runs = {}
        self.task = {}

    def issue(self, **changes):
        if self.task:
            self.goal.update(task=self.task["id"],previous=self.task["revision"])
        self.goal.update(changes)
        proof = co(self.owner,"preview",goal=self.goal)["proof"]
        self.task = co(self.owner,"confirm",goal=self.goal,proof=proof,confirmed=True)
        self.key = dict(id=self.task["id"],revision=self.task["revision"])
        self.runs.clear()
        return self.task

    def view(self, user=None):
        return co(user or self.owner, "get",id=self.task["id"])

    def offer(self, role="proposal", **changes):
        job=self.goal[role]
        work=dict(task=self.task["id"],revision=self.task["revision"],slot=role,host=job["host"],
                  device="测试电脑",window=dict(window_tokens=16384,used_tokens=4000))
        work.update(changes)
        packet=co(self.actors[role],"packet",work=work)
        r=packet["receipt"]
        assert C.digest(packet["text"])==r["projection"]
        return packet,dict(work=work,proof=packet["proof"],projection=r["projection"],
                           pins=r["pins"],handle=C.key("h_"),confirmed=True)

    def claim(self, role="proposal", **kwargs):
        _,args=self.offer(role,**kwargs)
        claimed=co(self.actors[role],"claim",**args)
        lease=dict(id=claimed["id"], revision=self.task["revision"],attempt=claimed["attempt"],seq=1,
                   handle=args["handle"])
        data=dict(slot=role,target=claimed["target"],basis=self.task["basis"],projection=args["projection"],
                  pins=args["pins"],native=C.digest(claimed["id"]+role),format="markdown",content=role+" MX-02 待核",
                  validation="核对三个事件及两条依据",confirmed=True)
        self.runs[role]=dict(lease=lease,result=data)
        return self.runs[role]

    def submit(self,role="proposal",**changes):
        if role not in self.runs:
            self.claim(role)
        args=self.runs[role]
        return co(self.actors[role],"submit",lease=args["lease"],result={**args["result"],**changes})

    def review(self, passed=True):
        seal=self.view(self.reviewer)["seal"]
        return co(self.reviewer,"review",**self.key,seal=seal,passed=passed,note="核对完成",
                  checked_facts=passed,checked_outputs=passed)

    def preview(self):
        data=co(self.owner,"acceptance",**self.key)
        return dict(**self.key,proof=data["proof"],captured=data["preview"]["captured"],
                    approve=True,note="签收数量已核对",confirmed=True)

    def ready(self):
        self.issue()
        self.submit("demo")
        self.submit()
        self.review()
        return self.preview()

    def approve(self):
        args=self.ready()
        receipt=co(self.owner,"decide",**args)
        return dict(**self.key,action=receipt["action"],proof=args["proof"],confirmed=True)

    def progress(self):
        return C.scalar(self.owner.db,"SELECT progress FROM projects WHERE id=?",(self.project,))


@pytest.fixture
def case(users):
    return Case(users)


def test_normal_in_reverse_arrival_order_and_lesson_lifecycle(case):
    x=case
    args=x.approve()
    assert x.progress()==0 and x.view()["state"]=="approved"
    assert x.view()["slots"][0]["meta"]["slot"]=="proposal"
    assert x.view(x.writer)["slots"][1].get("content") is None
    assert "proof" not in x.view(x.writer)["decision"] and "seal" not in x.view(x.writer)["review"]
    assert not call(x.writer,"session.list",scope="team")["items"]
    with denied():
        call(x.writer,"session.get",id=x.src["id"])
    with denied():
        co(x.reviewer,"execute",**args)
    first=co(x.owner,"execute",**args)
    assert first==co(x.owner,"execute",**args) and first["state"]=="archived"
    assert x.progress()==90 and first["project_revision"]==2
    assert C.scalar(x.owner.db,"SELECT count(*) FROM project_changes WHERE project=?",(x.project,))==2
    lid=co(x.writer,"propose",**x.key,body="按签收",exception="不含备件",expires=C.now()+1800)["id"]
    assert not co(x.builder,"lessons",id=x.key["id"])["items"]
    with denied():
        co(x.writer,"moderate",**x.key,lesson=lid,decision="approved")
    co(x.reviewer,"moderate",**x.key,lesson=lid,decision="approved")
    assert [r["id"] for r in co(x.builder,"lessons",id=x.key["id"],q="签收")["items"]]==[lid]
    with denied():
        co(x.other,"lessons",id=x.key["id"])
    co(x.owner,"moderate",**x.key,lesson=lid,decision="withdrawn")
    assert not co(x.builder,"lessons",id=x.key["id"])["items"]


def test_upload_only_visible_events_and_append(case):
    x=case
    assert co(x.owner,"capture",**x.original)["existing"]
    newer={**x.original,"events":[*x.original["events"],dict(kind="correction",text="更正，必须足量签收")]}
    with denied(409):
        co(x.owner,"capture",**newer)
    v2=co(x.owner,"capture",**newer,previous=1)
    assert v2["id"]==x.src["id"] and v2["version"]==2
    record=call(x.owner,"session.get",id=v2["id"],view="events")
    assert record["process"]["correction_count"]==2
    assert record["events"][-1]["text"]==record["events"][2]["text"]
    assert not record["published"]
    with denied(409):
        co(x.owner,"capture",**{**newer,"events":newer["events"][:3]},previous=2)
    for event in (dict(kind="assistant",text="<think>private</think>"),dict(kind="tool",text="internal")):
        with denied(422):
            co(x.owner,"capture",**{**x.original,"events":[*x.original["events"],event]})
    args=dict(channel="dingtalk",message_id="m001",title="新转发",sender="发起人声明",text="请核实",confirmed=True)
    one=co(x.owner,"intake",**args)
    assert co(x.owner,"intake",**args)["id"]==one["id"]
    with denied(409):
        co(x.owner,"intake",**{**args,"text":"另外一条"})
    with denied(404):
        call(x.other,"session.get",id=one["id"])


def test_plan_scope_compaction_and_wrong_party(case):
    x=case
    for changes in [dict(corrections=[]),dict(reviewer=x.owner.uid),dict(sha="1"*64),
                    dict(expires=C.now()-1),dict(include=[100])]:
        with denied():
            co(x.owner,"preview",goal={**x.goal,**changes})
    initial=co(x.owner,"preview",goal=x.goal)
    with denied(409):
        co(x.owner,"confirm",goal={**x.goal,"purpose":"拿去营销"},proof=initial["proof"],confirmed=True)
    assert C.scalar(x.owner.db,"SELECT count(*) FROM co_tasks")==0
    x.issue()
    packet,args=x.offer()
    r=packet["receipt"]
    assert r["omitted"]==[2] and r["included"]==[1,3,4,5]
    assert r["bytes"]<=r["meter"]["available_bytes"]<r["before"]
    assert "首稿" not in packet["text"] and "拆单" in packet["text"] and "项目方法第 2 项" in packet["text"]
    complete,_=x.offer(window=dict(window_tokens=100000,used_tokens=0))
    assert complete["receipt"]["omitted"]==[] and "首稿" in complete["text"]
    for changes in [dict(window=None),dict(window=dict(window_tokens=3072,used_tokens=511)),
                    dict(host="DSH"),dict(device="D:\\secret")]:
        with denied():
            x.offer(**changes)
    for changes in [dict(pins=args["pins"][:-1]),dict(projection="a"*64),dict(confirmed=False)]:
        with denied(409):
            co(x.writer,"claim",**{**args,**changes})
    assert not x.view()["expenses"]["attempts"]
    with denied():
        co(x.builder,"claim",**args)
    with denied(404):
        x.view(x.other)
    assert not co(x.other,"list")["items"]
    assert not co(x.other,"directory",project=x.project)["people"]
    assert co(x.owner,"impact",source=x.src["id"])["total"]==1
    with denied():
        co(x.writer,"impact",source=x.src["id"])
    with denied():
        co(x.writer,"configure",project=x.project,lead=x.writer.uid,generation=1,enabled=True,confirmed=True)


def test_budget_limit_and_explicit_transfer(case):
    x=case
    x.issue(parallel=1)
    orig=x.claim()
    with denied(409):
        x.claim("demo")
    with denied(409):
        x.claim()
    lease=orig["lease"]
    with denied(403):
        co(x.writer,"signal",lease={**lease,"handle":C.key("bad_")},status="running")
    co(x.writer,"signal",lease=lease,status="waiting_input")
    with denied(409):
        x.submit()
    lease["seq"]+=1
    co(x.writer,"signal",lease=lease,status="uncertain")
    lease["seq"]+=1
    with denied(409):
        x.submit()
    with denied(422):
        co(x.owner,"release",**x.key,slot="proposal",attempt=1,reconciled=False)
    co(x.owner,"release",**x.key,slot="proposal",attempt=1,reconciled=True)
    next_run=x.claim(device="接手机")
    assert next_run["lease"]["attempt"]==2
    with denied(409):
        co(x.writer,"submit",**orig)
    x.submit()
    x.submit("demo")
    assert x.view()["expenses"]["attempts"]==3
    with denied(422,"额度"):
        x.issue(budget=2048)
    preview=co(x.owner,"preview",goal={**x.goal,"budget":150000})
    x.goal["budget"]=sum(preview["plan"]["minimum"].values())
    x.issue()
    with denied(409,"额度"):
        x.claim()


@pytest.mark.parametrize("slot",["demo","proposal"])
def test_revocation_between_returns_and_reissue(case,slot):
    x=case
    x.issue()
    x.claim()
    x.claim("demo")
    first="demo" if slot=="proposal" else "proposal"
    x.submit(first)
    co(x.owner,"revoke",**x.key,slot=slot,reason="本轮停用")
    with denied():
        x.submit(slot)
    inspect=x.view(x.actors[first])
    assert inspect["effective"]=="blocked"
    by_slot={r["slot"]:r for r in inspect["slots"]}
    assert "content" in by_slot[first] and "content" not in by_slot[slot]
    with denied():
        x.view(x.actors[slot])
    with denied():
        co(x.owner,"acceptance",**x.key)
    old=x.runs[slot]
    x.issue()
    with denied(409):
        co(x.actors[slot],"submit",**old)
    assert x.view()["revision"]==2 and not x.view()["expenses"]["attempts"]


def test_submission_checks_and_human_separation(case):
    x=case
    x.issue()
    first=x.claim()
    other=x.claim("demo")
    for changes in (dict(slot="demo"),dict(basis="0"*64),dict(content="MX-02 完成"),
                    dict(pins=[]),dict(target=other["result"]["target"])):
        with denied():
            x.submit(**changes)
    with denied():
        co(x.builder,"submit",**first)
    x.submit()
    with denied():
        x.submit()
    with denied():
        co(x.owner,"acceptance",**x.key)
    with denied(409):
        x.submit("demo",native=first["result"]["native"])
    x.submit("demo")
    check=dict(**x.key,seal=x.view()["seal"],passed=True,note="确认",checked_facts=True,checked_outputs=True)
    for wrong in (x.owner,x.writer,x.other):
        with denied():
            co(wrong,"review",**check)
    with denied(422):
        co(x.reviewer,"review",**{**check,"checked_facts":False})
    with denied(409):
        co(x.reviewer,"review",**{**check,"seal":"1"*64})
    assert x.review(False)["state"]=="returned" and x.progress()==0
    assert not C.scalar(x.owner.db,"SELECT count(*) FROM co_actions")
    assert x.view()["review"]["note"]=="核对完成"


@pytest.mark.parametrize("change",["person","role","source","visibility","progress","withdraw","knowledge",
                                   "knowledge_content","project","output","expiry","target","switch","asset"])
def test_every_dependency_rechecked_at_execution(case,change,monkeypatch):
    x=case
    args=x.approve()
    db=x.owner.db
    if change=="person":
        C.update(db,"users",x.writer.uid,dict(active=0))
        C.update(db,"users",x.writer.uid,dict(active=1))
    elif change=="role":
        C.insert(db,"grants",dict(uid=x.reviewer.uid,tool="collab.review",allow=0))
    elif change=="source":
        co(x.owner,"capture",**{**x.original,"events":[*x.original["events"],dict(kind="decision",text="改期")]},previous=1)
    elif change=="visibility":
        call(x.owner,"session.publish",id=x.src["id"],version=1,confirm_team=True)
        call(x.owner,"session.unpublish",id=x.src["id"])
    elif change=="progress":
        call(x.owner,"project.progress",id=x.project,revision=1,progress=31,status="active",as_of="2026-12-03")
    elif change=="withdraw":
        co(x.owner,"revoke",**x.key,reason="需求已改变")
    elif change=="knowledge":
        C.update(db,"kb_contributions","kd_1",dict(stage="withdrawn"))
    elif change=="knowledge_content":
        db.execute("UPDATE kb_sections SET content='需求变更' WHERE doc='kd_1'")
    elif change=="project":
        co(x.owner,"configure",project=x.project,lead=x.owner.uid,generation=1,enabled=False,confirmed=True)
        co(x.owner,"configure",project=x.project,lead=x.owner.uid,generation=2,enabled=True,confirmed=True)
    elif change=="output":
        db.execute("UPDATE co_outputs SET content='更换后的交付'")
    elif change=="expiry":
        db.execute("UPDATE co_plans SET expires=1")
    elif change=="target":
        call(x.writer,"session.archive",id=x.runs["proposal"]["result"]["target"],version=1)
    elif change=="switch":
        monkeypatch.setenv("EDONE_COLLAB","0")
    elif change=="asset":
        co(x.writer,"withdraw",**x.key,slot="proposal",output=x.view()["slots"][0]["output"])
    with denied():
        co(x.owner,"execute",**args)
    assert x.progress()==(31 if change=="progress" else 0)
    assert C.scalar(db,"SELECT count(*) FROM co_actions WHERE state='done'")==0


def test_manual_progress_independent_return_and_stale_previews(case):
    x=case
    args=x.ready()
    with denied(409):
        co(x.owner,"decide",**{**args,"proof":"d"*64})
    with denied(409):
        co(x.owner,"decide",**{**args,"captured":C.now()-610})
    as_mcp=C.Context(x.owner.db, x.owner.user, "mcp",scopes=list(C.TOOLS))
    assert not as_mcp.can("collab.decide")
    with denied(403):
        co(as_mcp,"decide",**args)
    call(x.owner,"project.progress",id=x.project,revision=1,progress=44,status="active",as_of="2026-12-02")
    with denied(409):
        co(x.owner,"decide",**args)
    assert co(x.owner,"decide",**{**x.preview(),"approve":False})["state"]=="returned"
    assert x.progress()==44 and not C.scalar(x.owner.db,"SELECT count(*) FROM co_actions")
    x.issue(progress=None)
    assert len(co(x.owner,"revision",id=x.key["id"],version=1)["outputs"])==2
    x.submit()
    x.submit("demo")
    x.review()
    approval=x.preview()
    pending=co(x.owner,"decide",**approval)
    co(x.owner,"execute",**x.key,proof=approval["proof"],action=pending["action"],confirmed=True)
    assert x.progress()==44


def race(ctx, name, *payloads):
    barrier=Barrier(len(payloads))
    def run(args):
        with C.connection() as db:
            user=C.Context(db,dict(ctx.user))
            barrier.wait(timeout=10)
            try:
                return co(user, name, **args)
            except C.Problem as exc:
                return {"error":exc.status}
    with concurrent.futures.ThreadPoolExecutor(len(payloads)) as pool:
        return list(pool.map(run,payloads))


def test_parallel_claims_and_concurrent_approval_reconcile(case):
    x=case
    x.issue()
    args=x.offer()[1]
    out=race(x.writer,"claim",args,{**args,"handle":C.key("h_")})
    assert sum(r.get("error")==409 for r in out)==1
    assert x.view()["expenses"]["attempts"]==1
    decision=x.ready()
    replies=race(x.owner,"decide",decision,decision)
    assert sum(r.get("error")==409 for r in replies)==1
    act=next(r["action"] for r in replies if not r.get("error"))
    cmd=dict(**x.key,action=act,proof=decision["proof"],confirmed=True)
    a,b=race(x.owner,"execute",cmd,cmd)
    assert a==b and a["state"]=="archived"
    assert C.scalar(x.owner.db,"SELECT count(*) FROM co_decisions")==1
    assert C.scalar(x.owner.db,"SELECT count(*) FROM co_events WHERE event='archived'")==1


def test_idempotent_ack_and_rollback_after_write(case,monkeypatch):
    x=case
    args=x.approve()
    handler=C.TOOLS["project.progress"].handler
    def fail(*a,**kw):
        handler(*a,**kw)
        raise C.Problem(409,"撤销本事务")
    with monkeypatch.context() as patch:
        patch.setattr(C.TOOLS["project.progress"],"handler",fail)
        with denied(409):
            co(x.owner,"execute",**args)
    assert x.progress()==0 and x.view()["action"]["state"]=="pending"
    first=C.dispatch(x.owner,"collab.execute",args,request_id="same-request")
    second=C.dispatch(x.owner,"collab.execute",args,request_id="same-request")
    assert first==second
    with denied(409):
        C.dispatch(x.owner,"collab.execute",{**args,"confirmed":False},request_id="same-request")


def test_private_attachment_grants_and_changed_file(case):
    x=case
    body="交付说明".encode()
    m=call(x.writer,"material.upload",title="说明",filename="说明.md",body="说明",
           data_base64=base64.b64encode(body).decode())
    ref=dict(id=m["id"],sha=C.digest(body),version=1)
    x.issue()
    x.claim()
    with denied(403):
        x.submit(files=[ref])
    x.issue(files=True)
    x.submit(files=[ref])
    args=dict(**x.key,slot="proposal",file=ref["id"])
    with denied():
        co(x.builder,"file",**args)
    with denied():
        co(x.other,"file",**args)
    with denied(404):
        call(x.owner,"session.get",id=ref["id"])
    with denied(403):
        co(x.reviewer,"file",**args)
    assert base64.b64decode(co(x.owner,"file",**args)["base64"])==body
    x.submit("demo")
    x.review()
    accepted=x.preview()
    assert base64.b64decode(co(x.reviewer,"file",**args)["base64"])==body
    C.insert(x.owner.db,"grants",dict(uid=x.reviewer.uid,tool="collab.review",allow=0))
    with denied():
        co(x.reviewer,"file",**args)
    with denied():
        x.view(x.reviewer)
    assert not co(x.reviewer,"list")["items"]
    x.owner.db.execute("DELETE FROM grants WHERE uid=?",(x.reviewer.uid,))
    materials.path(ref["id"],ref["sha"]).write_bytes(b"x"*len(body))
    with denied(409):
        co(x.owner,"decide",**accepted)
    with denied(409):
        co(x.reviewer,"file",**args)


def test_recheck_mcp_scopes_and_expiration(case):
    x=case
    x.issue()
    args=x.offer()[1]
    scopes=["collab.capabilities","collab.get","collab.claim","collab.packet","collab.signal","collab.submit",
            "session.get","session.register","project.get","kb.read"]
    def remote(names):
        return C.Context(x.writer.db,dict(x.writer.user),"mcp",scopes=names)
    for missing in ("kb.read","project.get","collab.submit","session.get","collab.claim"):
        with denied(403):
            co(remote([s for s in scopes if s!=missing]),"claim",**args)
    assert "selected" not in x.view(remote(scopes))
    assert "collab.decide" not in [t["name"] for t in co(remote(scopes),"capabilities",project=x.project)["tools"]]
    x.claim()
    x.owner.db.execute("UPDATE co_runs SET lease=1")
    with denied(409,"超时"):
        x.submit()
    assert x.view()["slots"][0]["expired"]
    with denied(409):
        x.claim()


@pytest.mark.parametrize("unpublish",[True,False])
def test_published_target_invalidates_prior_private_binding(case,unpublish):
    x=case
    args=x.approve()
    target=x.runs["demo"]["result"]["target"]
    call(x.builder,"session.publish",id=target,version=1,confirm_team=True)
    if unpublish:
        call(x.builder,"session.unpublish",id=target)
    with denied(409):
        co(x.owner,"execute",**args)
    assert x.progress()==0


@pytest.mark.parametrize("participant,permission",[("reviewer","collab.review"),("builder","collab.submit"),
                                                  ("writer","kb.read"),("builder","project.get")])
def test_reinstatement_does_not_restore_old_approval(case,participant,permission):
    x=case
    args=x.approve()
    actor=getattr(x,participant)
    for grants in ({permission:False},{}):
        access.manage(x.owner,actor.uid,access.SetUser(role=actor.user["role"],active=True,grants=grants))
    with denied():
        co(x.owner,"execute",**args)
    assert C.scalar(x.owner.db,"SELECT state FROM co_actions")=="cancelled" and x.progress()==0


def test_recheck_other_draft_before_second_submission(case):
    x=case
    x.issue()
    x.submit("demo")
    x.claim()
    call(x.builder,"session.archive",id=x.runs["demo"]["result"]["target"],version=1)
    with denied(409):
        x.submit()
    assert x.view()["effective"]=="blocked"
    assert co(x.owner,"list")["items"][0]["effective"]=="blocked"
    assert C.scalar(x.owner.db,"SELECT count(*) FROM co_outputs")==1


def test_project_readiness_and_disabled_lead(case):
    x=case
    args=dict(project=x.project)
    assert not co(x.writer,"capabilities",**args)["ready"]
    x.issue()
    assert co(x.writer,"capabilities",**args)["ready"]
    assert not co(x.other,"capabilities",**args)["ready"]
    co(x.owner,"configure",**args,lead=x.reviewer.uid,generation=1,enabled=True,confirmed=True)
    assert co(x.reviewer,"directory",**args)["lead"]
    co(x.owner,"configure",**args,lead=x.reviewer.uid,generation=2,enabled=False,confirmed=True)
    assert not co(x.reviewer,"directory",**args)["people"]
    assert not co(x.writer,"capabilities",**args)["ready"]


def test_long_critical_chinese_text_refuses_impossible_grant(case):
    x=case
    events=x.original["events"]+[dict(kind="failure",text="长文例外"*32000)]
    s=co(x.owner,"capture",**{**x.original,"events":events},previous=1)
    with denied(409,"容量"):
        x.issue(version=2,sha=s["sha"],budget=900000)
    assert C.scalar(x.owner.db,"SELECT count(*) FROM co_tasks")==0


def test_compact_when_task_budget_is_lower_than_manual_window_and_resume(case):
    x = case
    x.goal["proposal"]["host"] = "manual"
    x.goal["demo"]["host"] = "manual"
    goal = co(x.owner, "preview", goal=x.goal)["plan"]
    x.issue(budget=sum(goal["minimum"].values()))
    window = dict(window_tokens=351024, used_tokens=0, reserve_tokens=512)
    snap, args = x.offer(window=window)
    assert snap["receipt"]["omitted"] == [2]
    task = x.claim(window=window)
    x.claim("demo", window=window)
    lease = task["lease"]
    same = co(x.writer, "packet", work=args["work"], lease=lease)
    assert same["text"] == snap["text"] and same["receipt"]["attempt"] == 1
    assert x.view()["expenses"]["reserved"] == x.goal["budget"]
    with denied(409):
        co(x.writer, "packet", work=args["work"])
    with denied(403):
        co(x.writer, "packet", work=args["work"], lease={**lease, "handle":C.key("bad_")})
    observed = lambda value: co(x.writer, "get", id=x.key["id"], handles={"proposal":value})
    assert observed(lease["handle"])["slots"][0]["resumable"]
    assert not observed(C.key("bad_"))["slots"][0]["resumable"]
    x.submit("demo")
    x.submit()
    x.review()


def test_blocked_pair_never_reveals_first_output_to_reviewer(case):
    x = case
    data = b"sample"
    m = call(x.writer,"material.upload",title="第一项",filename="a.txt",body="说明",
             data_base64=base64.b64encode(data).decode())
    x.issue(files=True)
    x.submit(files=[dict(id=m["id"],sha=C.digest(data),version=1)])
    co(x.owner,"revoke",**x.key,slot="demo",reason="取消第二项")
    detail = x.view(x.reviewer)
    assert detail["state"] == "blocked" and "content" not in detail["slots"][0]
    with denied(403):
        co(x.reviewer,"file",**x.key,slot="proposal",file=m["id"])
    assert x.view()["slots"][0]["content"]


def test_explicit_release_after_old_destination_archived(case):
    x = case
    x.issue()
    original = x.claim()
    call(x.writer,"session.archive",id=original["result"]["target"],version=1)
    assert x.view()["effective"] == "blocked"
    co(x.owner,"release",**x.key,slot="proposal",attempt=1,reconciled=True)
    assert x.view()["effective"] == "active" and not x.view(x.writer)["slots"][0].get("issue")
    x.claim(device="另一设备")
    x.submit()
    with denied(409):
        co(x.writer,"submit",**original)


@pytest.mark.parametrize("participant,permission", [
    ("writer","session.register"), ("reviewer","collab.file"), ("owner","collab.file"),
    ("owner","collab.acceptance")])
def test_preflight_denies_unfulfillable_roles(case,participant,permission):
    x = case
    actor = getattr(x,participant)
    C.insert(x.owner.db,"grants",dict(uid=actor.uid,tool=permission,allow=0))
    with denied():
        x.issue(files=True)


def test_create_replayed_after_response_loss(case):
    x = case
    proof = co(x.owner,"preview",goal=x.goal)["proof"]
    args = dict(goal=x.goal, proof=proof, confirmed=True)
    first = C.dispatch(x.owner,"collab.confirm",args,"stable-request-key")
    second = C.dispatch(x.owner,"collab.confirm",args,"stable-request-key")
    assert first==second and co(x.owner,"list")["total"]==1


def test_explicit_consent_minimal_review_pack_and_revision_changes(case):
    a=case
    a.issue()
    a.submit()
    a.submit("demo")
    initial=a.view(a.reviewer)
    assert not initial["review_export"] and initial["changes"]==[]
    with denied(403):
        co(a.reviewer,"review_pack",**a.key,seal=initial["seal"],confirmed=True)
    replacement=co(a.owner,"capture",**dict(a.original,host="Antigravity",
        events=[dict(kind="user",text="依据实收复核两份成果。"),dict(kind="assistant",text="不转交的草案")]))
    a.issue(source=replacement["id"],sha=replacement["sha"],corrections=[],include=[],
            purpose="先核对凭证",knowledge=a.goal["knowledge"][:1],review_export=True)
    changed=a.view()["changes"]
    assert any("更换来源" in label for label in changed)
    assert any("知识段落" in label for label in changed) and any("纠偏" in label for label in changed)
    assert "目标和验收标准已变更" in changed and "复核包导出权限已变更" in changed
    assert "签收" not in C.dump(changed)
    assert "changes" not in a.view(a.writer)
    a.submit()
    with denied(409):
        co(a.reviewer,"review_pack",**a.key,seal=initial["seal"],confirmed=True)
    a.submit("demo")
    view=a.view(a.reviewer)
    args=dict(**a.key,seal=view["seal"],confirmed=True)
    for member in (a.owner,a.writer,a.builder,a.other,C.Context(a.owner.db,a.reviewer.user,channel="mcp")):
        with denied():
            co(member,"review_pack",**args)
    for error,values in ((409,dict(seal=initial["seal"])),(422,dict(confirmed=False))):
        with denied(error):
            co(a.reviewer,"review_pack",**{**args,**values})
    result=co(a.reviewer,"review_pack",**args)
    assert C.digest(result["body"])==result["sha"]
    pack=json.loads(result["body"])
    assert pack["format"]=="edone.review.v1" and len(pack["deliveries"])==2
    assert [x["text"] for x in pack["events"]]==["依据实收复核两份成果。"]
    assert len(pack["knowledge"])==1 and all("待核" in r["content"] for r in pack["deliveries"])
    for secret in ("不转交的草案",a.owner.uid,a.reviewer.uid,a.writer.uid,a.project,a.task["id"],
                   args["seal"],a.runs["proposal"]["lease"]["handle"],"测试电脑",a.goal["source"]):
        assert secret not in result["body"]
    a.review()
    with denied(409):
        co(a.reviewer,"review_pack",**args)
    assert co(a.owner,"acceptance",**a.key)["preview"]["changes"]==changed


def test_explicit_review_export_rechecks_withdrawal(case):
    a=case
    a.issue(review_export=True)
    a.submit()
    a.submit("demo")
    view=a.view(a.reviewer)
    args=dict(**a.key,seal=view["seal"],confirmed=True)
    packet=co(a.reviewer,"review_pack",**args)
    assert json.loads(packet["body"])["corrections"]==a.goal["corrections"]
    co(a.writer,"withdraw",**a.key,slot="proposal",output=view["slots"][0]["output"])
    with denied(409):
        co(a.reviewer,"review_pack",**args)


def test_reactivating_export_requires_new_consent(case):
    a=case
    a.issue(review_export=True)
    assert a.view(a.writer)["review_export"]
    packet=json.loads(a.offer()[0]["text"])
    assert packet["review_export"] and "外发" in packet["scope"]
    a.submit()
    a.submit("demo")
    args=dict(**a.key,seal=a.view(a.reviewer)["seal"],confirmed=True)
    assert co(a.reviewer,"review_pack",**args)["sha"]
    for grants in ({"collab.review_pack":False},{}):
        access.manage(a.owner,a.reviewer.uid,access.SetUser(role=a.reviewer.user["role"],active=True,grants=grants))
        with denied():
            co(a.reviewer,"review_pack",**args)
    assert a.view()["state"]=="revoked"
    a.issue()
    assert a.view()["effective"]=="active" and a.key["revision"]==2


def test_capability_is_for_this_task_and_its_current_materials(case):
    a=case
    a.issue()
    args=dict(project=a.project)
    assert co(a.writer,"capabilities",**args,task=a.key["id"])["ready"]
    assert not co(a.writer,"capabilities",**args,task="co_other")["ready"]
    co(a.owner,"capture",**dict(a.original,previous=1,events=a.original["events"]+[dict(kind="user",text="换版")]))
    assert not co(a.writer,"capabilities",**args)["ready"]
    assert not co(a.writer,"capabilities",**args,task=a.key["id"])["ready"]


@pytest.mark.parametrize("already_claimed",[False,True])
def test_single_detachment_preserves_only_the_peers_read_access(case,already_claimed):
    a=case
    a.issue()
    packet, args=a.offer()
    if already_claimed:
        lease=a.claim()["lease"]
    co(a.builder,"revoke",**a.key,slot="demo",reason="不再使用该材料")
    read=dict(work=args["work"])
    if already_claimed:
        read["lease"]=lease
    retained=co(a.writer,"packet",**read)
    assert retained["read_only"] and retained["text"]==packet["text"]
    with denied():
        a.offer("demo")
    with denied(409):
        co(a.writer,"claim",**args)
    if already_claimed:
        with denied(409):
            co(a.writer,"signal",lease=lease,status="running")
        with denied(409):
            a.submit()
        with denied():
            co(a.writer,"packet",**dict(read,lease=dict(lease,handle=C.key("invalid_"))))
    co(a.owner,"revoke",**a.key,reason="撤回其余授权")
    with denied():
        co(a.writer,"packet",**read)


@pytest.mark.parametrize("first",["proposal","demo"])
@pytest.mark.parametrize("change",["withdraw","published","unpublished-draft","detach"])
def test_team_transition_during_two_deliveries(case,first,change):
    """Only the published revision governs both arrivals. A draft is still private."""
    x=case
    contributor=x.other
    initial=co(contributor,"capture",**x.original)
    content=x.original["events"]+[dict(kind="constraint",text="版本二按实际签收数量执行")]
    second=co(contributor,"capture",**dict(x.original,events=content,previous=1))
    assert second["version"]==2
    assert second["id"]==initial["id"]
    call(contributor,"session.publish",id=second["id"],version=2,confirm_team=True)
    x.issue(source=second["id"],version=2,sha=second["sha"])
    other="demo" if first=="proposal" else "proposal"
    for slot in [first,other]:
        text=x.offer(slot)[0]["text"]
        assert all(t in text for t in ["版本二按实际签收数量执行","更正，必须足量签收","第 1 项","第 2 项"])
        x.claim(slot)
    x.submit(first)
    if change=="withdraw":
        call(contributor,"session.unpublish",id=second["id"])
    elif change=="detach":
        co(x.actors[other],"revoke",**x.key,slot=other,reason="只停用本人引用")
    else:
        third=co(contributor,"capture",**dict(x.original,events=content+[dict(kind="user",text="版本三改为周报")],previous=2))
        assert third["version"]==3
        assert "版本三改为周报" not in C.dump(x.view())
        if change=="published":
            call(contributor,"session.publish",id=third["id"],version=3,confirm_team=True)
    if change=="unpublished-draft":
        x.submit(other)
        assert x.view(x.reviewer)["effective"]=="review"
        x.review()
        assert x.view()["state"]=="waiting"
        assert x.view()["source"]["version"]==2
    else:
        with denied():
            x.submit(other)
        with denied():
            x.preview()
        current=x.view()
        assert current["effective"]=="blocked" and "seal" not in current
        if change=="detach":
            assert "content" in next(r for r in x.view(x.actors[first])["slots"] if r["slot"]==first)
        else:
            assert not current["slots"] and "selected" not in current
        if change=="withdraw":
            call(contributor,"session.publish",id=second["id"],version=2,confirm_team=True)
            assert x.view()["effective"]=="blocked"
        if change=="published":
            with denied():
                x.issue()
            x.issue(source=third["id"],version=3,sha=third["sha"])
            assert x.key["revision"]==2
            assert "版本三改为周报" in x.offer()[0]["text"]
            assert x.view()["expenses"]["attempts"]==0
    assert x.progress()==0


@pytest.mark.parametrize("started", [True,False])
def test_stop_execution_keeps_read_grant_and_peer(case,started):
    x=case
    x.issue()
    if started:
        x.claim()
    params=dict(**x.key,slot="proposal",attempt=int(started),confirmed=True)
    for who in [x.writer,x.reviewer,x.builder,x.other]:
        with denied():co(who,"stop_run",**params)
    with denied(409):co(x.owner,"stop_run",**dict(params,attempt=2))
    assert co(x.owner,"stop_run",**params)["stopped"]
    assert x.view(x.writer)["slots"][0]["stopped"]
    assert x.view()["display"]=="partial_stop"
    if started:
        with denied():x.submit()
    read,args=x.offer()
    assert read["text"] and read["read_only"]
    with denied(409):co(x.writer,"claim",**args)
    x.submit("demo")
    assert x.view()["slots"][1]["content"]
    assert x.view()["display"]==co(x.owner,"list")["items"][0]["display"]=="execution_stopped"
    x.issue()
    assert not x.view()["slots"][0]["stopped"]
    x.claim()


def test_recall_execution_approval_does_not_revoke_results(case):
    x=case
    op=x.approve()
    params=dict(**x.key,action=op["action"],confirmed=True)
    with denied():co(x.reviewer,"cancel_action",**params)
    with denied(409):co(x.owner,"cancel_action",**dict(params,action="wrong"))
    co(x.owner,"cancel_action",**params)
    with denied(409):co(x.owner,"execute",**op)
    assert x.view()["action"]["state"]=="cancelled" and x.progress()==0
    assert x.view()["display"]==co(x.owner,"list")["items"][0]["display"]=="action_cancelled"
    assert all("content" in r for r in x.view(x.reviewer)["slots"])
    again=x.approve()
    co(x.owner,"execute",**again)
    with denied(409):co(x.owner,"cancel_action",**x.key,action=again["action"],confirmed=True)
    assert x.progress()==x.goal["progress"]
