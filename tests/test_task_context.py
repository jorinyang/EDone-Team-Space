"""End-to-end test of the team overlay with disposable owned journals only."""
import json

import pytest

from conftest import C,call
from test_collab_flow import Case,co,denied
from test_file_memory import A,B,start,append,share
from test_memory_reader import run,Meter
from test_bridge import Local
from bridge import edone_memory as reader, edone_bridge as bridge


def example(users):
    x=Case(users)
    b=append(x.owner,start(x.owner),"constraint","原排90分钟")
    b=append(x.owner,b,"correction","调整为45分钟",replaces=2)
    b=append(x.owner,b,"decision","检查备用讲义和投影",summary="器材清单")
    b=append(x.owner,b,"decision","仅本人看到的备忘")
    x.goal["memory"]=dict(id=b["id"],head=b["head"],parts=[4])
    return x,b


def test_missing_handoff_section_stops_confirmation_even_after_preview(users):
    from server import journal
    owner,actor,_=users
    b=append(owner,start(owner),"decision","逐项核对记录")
    args=dict(id=b["id"],head=b["head"],recipient=actor.uid,parts=[1,2],role="execute")
    preview=call(owner,"memory.preview",**args)
    part=preview["snapshot"]["parts"][1]
    file=journal.STATE/"journals"/b["id"]/"sections"/part["sha"]
    data=file.read_bytes()
    try:
        file.write_bytes(b"partial")
        with pytest.raises(C.Problem,match="校验失败"):
            call(owner,"memory.share",**args,proof=preview["proof"],confirmed=True)
        assert not call(actor,"memory.incoming")["items"]
    finally:
        file.write_bytes(data)
    assert call(owner,"memory.share",**args,proof=preview["proof"],confirmed=True)["id"]


def test_selected_task_evidence_is_lazy_role_bound_and_revocable(users,tmp_path):
    x,b=example(users)
    preview=co(x.owner,"preview",goal=x.goal)
    assert preview["memory"]["parts"][0]["text"].find("备用讲义")>=0
    assert "仅本人看到" not in str(preview) and "原排90" not in str(preview)
    assert "备用讲义" not in str(preview["plan"]) and "调整为45" not in str(preview["plan"])
    x.issue()
    work=x.offer()[1]["work"]
    packet=co(x.writer,"packet",work=work,receiver=A)
    assert "调整为45" in packet["text"] and "器材清单" in packet["text"]
    assert "备用讲义" not in packet["text"] and "仅本人看到" not in packet["text"]
    memory=json.loads(packet["text"])["memory"]
    ref=memory["id"]
    assert b["id"] not in packet["text"]
    assert call(x.writer,"memory.status",id=ref)["head"]==b["head"]
    for who in (x.reviewer,x.builder,x.other):
        with denied():
            call(who,"memory.index",id=ref,receiver=B)
    with denied():
        call(x.writer,"memory.index",id=ref)
    index=call(x.writer,"memory.index",id=ref,receiver=A)
    assert [r["part"] for r in index["items"]]==[4]
    assert memory["parts"][0]["uri"]==index["items"][0]["uri"]
    with denied():
        call(x.writer,"memory.section",id=ref,head=b["head"],part=5,sha="0"*64,receiver=A)
    with denied():
        share(x.writer,{"id":ref,"head":b["head"]},x.other,[4])
    view=co(x.reviewer,"get",id=x.key["id"],receiver=B)
    assert view["memory"]["id"]!=ref and "调整为45" in str(view["memory"])
    assert "备用讲义" not in str(view) and "仅本人看到" not in str(view)
    notes=[]
    client=reader.Reader(Local(x.writer),ref,"work",Meter(),root=tmp_path,notify=notes.append)
    item,=run(client,"index")["items"]
    assert "备用讲义" in run(client,"section",head=b["head"],part=4,sha=item["sha"])["body"]
    # Appending an ordinary private entry neither grants it nor closes the fixed task evidence.
    b=append(x.owner,b,"decision","新增私有内容")
    assert run(client,"index")["head"]==5 and "新增私有" not in str(x.view())
    separate=share(x.owner,b,x.writer,[4])
    co(x.owner,"revoke",**x.key,slot="proposal",reason="撤回本项")
    assert call(x.writer,"memory.status",id=ref)["state"]=="unavailable"
    with pytest.raises(bridge.BridgeError,match="REMOVE_CONTEXT"):
        client.check()
    assert notes and ref in notes[0]
    assert call(x.writer,"memory.index",id=separate["id"],receiver=A)["total"]==1
    assert call(x.reviewer,"memory.index",id=view["memory"]["id"],receiver=B)["total"]==1
    assert {i["ref"] for i in call(x.owner,"context.removals",ref=x.key["id"])["items"]}=={ref,x.key["id"]}


@pytest.mark.parametrize("event", ["pin","retract","close","revision"])
def test_task_memory_cannot_outlive_source_approval(users,event):
    x,b=example(users)
    x.goal["review_export"]=True
    x.issue()
    x.submit()
    x.submit("demo")
    view=co(x.reviewer,"get",id=x.key["id"],receiver=A)
    ref=view["memory"]["id"]
    call(x.reviewer,"memory.index",id=ref,receiver=A)
    pack=co(x.reviewer,"review_pack",**x.key,seal=view["seal"],confirmed=True)["body"]
    assert "调整为45" in pack and "器材清单" in pack and "备用讲义" not in pack
    assert ref not in pack and b["id"] not in pack
    x.review()
    args=x.preview()
    op=co(x.owner,"decide",**args)
    previous=dict(**x.key,action=op["action"],proof=args["proof"],confirmed=True)
    if event=="pin":
        append(x.owner,b,"correction","新要求是30分钟")
    elif event=="revision":
        x.issue(memory=None)
    else:
        call(x.owner,"memory."+event,id=b["id"],head=b["head"],confirmed=True,
             **({"seq":4} if event=="retract" else {}))
    with denied():
        co(x.owner,"execute",**previous)
    assert x.progress()==0
    assert C.scalar(x.owner.db,"SELECT state FROM co_actions WHERE id=?",(op["action"],))=="cancelled"
    assert call(x.reviewer,"memory.status",id=ref)["state"]=="unavailable"
    commands=call(x.reviewer,"context.pending",receiver=A)["items"]
    assert {i["kind"] for i in commands}>={"review","result","task_memory"}
    assert all("备用讲义" not in str(i) and "REMOVE_CONTEXT" in i["instruction"] for i in commands)


def test_only_current_first_party_complete_sections_can_be_planned(users):
    x,b=example(users)
    foreign=share(x.owner,b,x.writer,[4])
    for bad in (dict(head=4),dict(parts=[4,4]),dict(parts=[]),dict(parts=[99]),
                dict(id=foreign["id"]),dict(id=start(x.other)["id"],head=1,parts=[1])):
        with denied():
            co(x.owner,"preview",goal=dict(x.goal,memory={**x.goal["memory"],**bad}))
    preview=co(x.owner,"preview",goal=x.goal)
    append(x.owner,b,"note","待整理")
    with denied():
        co(x.owner,"confirm",goal=x.goal,proof=preview["proof"],confirmed=True)


@pytest.mark.parametrize("by_review", [True,False])
def test_return_requires_a_new_instruction_without_copying_private_notes(users,by_review):
    x=Case(users)
    x.issue(review_export=True)
    x.submit()
    x.submit("demo")
    old="内部评语勿转发"
    if by_review:
        co(x.reviewer,"review",**x.key,seal=x.view()["seal"],passed=False,note=old,
           checked_facts=False,checked_outputs=False)
    else:
        x.review()
        co(x.owner,"decide",**dict(x.preview(),approve=False,note=old))
    assert x.view()["needs_rework"]
    revision=dict(x.goal,task=x.key["id"],previous=1)
    with denied(422):
        co(x.owner,"preview",goal=revision)
    x.issue(rework="补上预约码并复测无效输入")
    body=x.offer()[0]["text"]
    assert "补上预约码" in body and old not in body
    assert "补上预约码" in x.view(x.reviewer)["rework"]
    x.submit()
    x.submit("demo")
    pack=co(x.reviewer,"review_pack",**x.key,seal=x.view()["seal"],confirmed=True)["body"]
    assert "补上预约码" in pack and old not in pack
    x.review(False)
    with denied(422):
        co(x.owner,"preview",goal=dict(x.goal,previous=2))


def test_linked_validation_targets_this_revisions_output_without_sharing_the_body(users):
    x=Case(users)
    x.issue(validate_first=True,review_export=True)
    with denied(409):
        x.offer("demo")
    first=x.submit(content="第一份独有正文 MX-02 待核")
    assert "第一份独有正文" not in str(x.view(x.builder))
    bundle=x.offer("demo")[0]
    assert "第一份独有正文" not in bundle["text"]
    target=json.loads(bundle["text"])["validates"]
    assert target=={"id":first["id"],"sha":first["sha"]}
    assert target==bundle["receipt"]["validates"]
    x.claim("demo")
    for wrong in (None,dict(target,id="out_stale"),dict(target,sha="0"*64)):
        with denied():
            x.submit("demo",validates=wrong)
    result=x.submit("demo",validates=target)
    assert result["state"]=="review"
    view=x.view(x.reviewer)
    assert view["slots"][1]["meta"]["validates"]==target
    pack=json.loads(co(x.reviewer,"review_pack",**x.key,seal=view["seal"],confirmed=True)["body"])
    assert pack["deliveries"][1]["validated_sha"]==first["sha"]
    assert first["id"] not in str(pack)
    x.review()
    co(x.owner,"decide",**x.preview())


def test_withdrawal_stops_dependent_validation_without_widening_result_access(users):
    x=Case(users)
    x.issue(validate_first=True)
    first=x.submit()
    _,args=x.offer("demo")
    response=co(x.builder,"packet",work=args["work"],receiver=B)
    attempt=co(x.builder,"claim",receiver=B,**args)
    co(x.writer,"withdraw",**x.key,slot="proposal",output=first["id"])
    cmd,=call(x.builder,"context.pending",receiver=B)["items"]
    assert cmd["id"]==response["copy"]["id"]
    assert C.scalar(x.owner.db,"SELECT status FROM co_runs WHERE id=?",(attempt["id"],))=="cancelled"
    assert x.view()["effective"]=="blocked"


def test_http_task_mcp_reader_and_cli_confirmation(users,tmp_path,monkeypatch):
    from test_collab_bridge import Endpoint, SCOPE, WINDOW
    from bridge import edone_collab as cli
    monkeypatch.setenv("EDONE_SYNC_DIR",str(tmp_path/"work"))
    x,b=example(users)
    x.issue(validate_first=True)
    first=x.submit()
    with pytest.raises(bridge.BridgeError):
        cli.Desk(Endpoint(x.builder)).plan(x.key["id"],"demo","验证端",window=WINDOW)
    allowed=SCOPE+["memory.index","memory.section","memory.status"]
    http=Endpoint(x.builder,allowed)
    desk=cli.Desk(http)
    plan=desk.plan(x.key["id"],"demo","验证端",window=WINDOW)
    assert plan["validates"]["sha"]==first["sha"]
    notes=[]
    adapter=reader.Reader(http,plan["memory_ref"],"validator",Meter(),root=tmp_path,notify=notes.append)
    entry,=run(adapter,"index")["items"]
    assert "备用讲义" in run(adapter,"section",head=b["head"],part=4,sha=entry["sha"])["body"]
    desk.claim(plan["projection"])
    result=tmp_path/"validation.txt"
    result.write_text("MX-02 待核。检查投影和备用讲义。",encoding="utf8")
    info=desk.inspect(result)[1]
    for wrong in (None,"1"*64):
        with pytest.raises(bridge.BridgeError,match="validated-sha"):
            desk.submit(info["content_sha"],"已测",filename=result,native_id="local",validated_sha=wrong)
    assert desk.submit(info["content_sha"],"已测",filename=result,native_id="local",
                       validated_sha=first["sha"])["state"]=="review"
    append(x.owner,b,"correction","改为60分钟")
    with pytest.raises(bridge.BridgeError,match="REMOVE_CONTEXT"):
        adapter.check()
    assert len(notes)==1
    assert desk.check_control(report=True)["removed"]


def test_legacy_archive_instead_of_progress_is_an_explicit_narrower_instruction(users):
    x=Case(users)
    payload=x.ready()
    co(x.owner,"decide",**dict(payload,approve=False,note="内部不公开的项目意见"))
    change=dict(x.goal,task=x.key["id"],previous=1,progress=None)
    with denied(422):
        co(x.owner,"preview",goal=dict(change,rework=""))
    preview=co(x.owner,"preview",goal=change)
    assert "撤销原定的项目进度更新" in preview["plan"]["goal"]["rework"]
    x.issue(progress=None)
    body=x.offer()[0]["text"]
    assert "撤销原定的项目进度更新" in body and "内部不公开" not in body


@pytest.mark.parametrize("before",["claim","submit","review","execute"])
def test_unavailable_selected_bytes_block_continuation(users,before):
    from server import journal
    x,b=example(users)
    x.issue()
    work=x.offer()[1]
    if before!="claim":
        x.claim()
    if before in ("review","execute"):
        x.submit()
        x.submit("demo")
        seal=x.view()["seal"]
    if before=="execute":
        x.review()
        args=x.preview()
        action=co(x.owner,"decide",**args)["action"]
    sha=C.scalar(x.owner.db,"SELECT sha FROM fm_parts WHERE book=? AND part=4",(b["id"],))
    file=journal.STATE/"journals"/b["id"]/"sections"/sha
    data=file.read_bytes()
    try:
        file.write_bytes(b"incomplete")
        with pytest.raises(C.Problem,match="校验失败") as error:
            if before=="claim":
                co(x.writer,"claim",**work)
            elif before=="submit":
                x.submit()
            elif before=="review":
                co(x.reviewer,"review",**x.key,seal=seal,passed=True,note="已经验算",
                   checked_facts=True,checked_outputs=True)
            else:
                co(x.owner,"execute",**x.key,action=action,proof=args["proof"],confirmed=True)
        assert error.value.status==503 and x.progress()==0
    finally:
        file.write_bytes(data)
    if before=="execute":
        co(x.owner,"execute",**x.key,action=action,proof=args["proof"],confirmed=True)
        assert x.progress()==90


@pytest.mark.parametrize("change",["follow","source","permission"])
def test_status_tracks_current_visibility_and_does_not_reinstate_consent(users,change,monkeypatch):
    from server import access,journal
    from test_file_memory import original
    x=Case(users)
    other=original(x.owner)
    b=call(x.owner,"memory.follow",**other,confirmed=True)
    x.issue(memory=dict(id=b["id"],head=b["head"],parts=[2]))
    packet=co(x.writer,"packet",work=x.offer()[1]["work"],receiver=A)
    ref=json.loads(packet["text"])["memory"]["id"]
    counter=lambda:C.scalar(x.owner.db,"SELECT count(*) FROM cm_copies WHERE ref=?",(ref,))
    with monkeypatch.context() as m:
        m.setattr(journal,"load",lambda *args:pytest.fail("poll read a journal file"))
        m.setattr(journal.handoffs,"open_text",lambda *args:pytest.fail("poll read a transcript"))
        assert call(x.writer,"memory.status",id=ref)["state"]=="current" and counter()==0
    call(x.writer,"memory.index",id=ref,receiver=A)
    if change=="permission":
        for grants in ({"memory.section":False},{}):
            access.manage(x.owner,x.writer.uid,access.SetUser(role=x.writer.user["role"],active=True,grants=grants))
    else:
        sid=(other if change=="follow" else x.src)["id"]
        call(x.owner,"session.publish",id=sid,version=1,confirm_team=True)
        call(x.owner,"session.unpublish",id=sid)
    assert call(x.writer,"memory.status",id=ref)["state"]=="unavailable"
    with denied():
        call(x.writer,"memory.index",id=ref,receiver=B)
    assert counter()==1
    assert {r["kind"] for r in call(x.writer,"context.pending",receiver=A)["items"]}>={"packet","task_memory"}


def test_detailed_review_is_sealed_and_private(users):
    x,_=example(users)
    x.issue()
    x.submit()
    x.submit("demo")
    args=dict(**x.key,seal=x.view()["seal"],passed=True,checked_facts=True,checked_outputs=True)
    for note in (" ","评"*2001):
        with denied(422):
            co(x.reviewer,"review",**args,note=note)
    note="核对结果\n"+"辅助建议与复验记录："+"逐条复测，核对最新纠偏。"*20+"\n未验证：现场教室。"
    co(x.reviewer,"review",**args,note=note)
    assert x.view()["review"]["note"]==note
    assert "现场教室" not in str(x.view(x.writer))
    args=x.preview()
    x.owner.db.execute("UPDATE co_reviews SET note='changed' WHERE task=?",(x.key["id"],))
    with denied(409):
        co(x.owner,"decide",**args)


@pytest.mark.parametrize("linked",[True,False])
def test_stopping_first_before_delivery_keeps_only_applicable_work_available(users,linked):
    x=Case(users)
    x.issue(validate_first=linked)
    co(x.owner,"stop_run",**x.key,slot="proposal",attempt=0,confirmed=True)
    state="execution_stopped" if linked else "partial_stop"
    view=x.view(x.builder)
    assert view["display"]==state and view["slots"][1]["stopped"]==linked
    assert co(x.owner,"list",project=x.project)["items"][0]["display"]==state
    packet,claim=x.offer("demo")
    assert packet["read_only"]==linked
    if linked:
        assert view["slots"][1]["upstream_stopped"] and "validates" not in packet["receipt"]
        with denied(409):
            co(x.builder,"claim",**claim)
    else:
        co(x.builder,"claim",**claim)


def test_real_desk_can_cancel_but_cannot_continue_when_peer_withdraws(users,tmp_path,monkeypatch):
    from test_collab_bridge import Endpoint, WINDOW
    from bridge import edone_collab as cli
    monkeypatch.setenv("EDONE_SYNC_DIR",str(tmp_path/"blocked-desk"))
    x=Case(users)
    x.issue()
    desk=cli.Desk(Endpoint(x.builder))
    plan=desk.plan(x.key["id"],"demo","验证端",window=WINDOW)
    desk.claim(plan["projection"])
    out=x.submit()
    co(x.writer,"withdraw",**x.key,slot="proposal",output=out["id"])
    for status in ("running","waiting_input","uncertain"):
        with pytest.raises(bridge.BridgeError):
            desk.signal(status)
    result=desk.signal("cancelled")
    assert result["status"]=="cancelled" and result["removed"]
    assert "REMOVE_CONTEXT" in result["instruction"]
    assert call(x.owner,"context.removals",ref=x.key["id"])["counts"]["removed"]==1


@pytest.mark.parametrize("phase",["active","approved"])
def test_archiving_a_followed_session_closes_only_its_dependent_work(users,phase):
    from test_file_memory import original
    x=Case(users)
    src=original(x.owner)
    b=call(x.owner,"memory.follow",**src,confirmed=True)
    co(x.owner,"confirm",goal=x.goal,proof=co(x.owner,"preview",goal=x.goal)["proof"],confirmed=True)
    x.goal["memory"]=dict(id=b["id"],head=b["head"],parts=[2])
    if phase=="active":
        x.issue()
        work=x.offer()[1]
        packet=co(x.writer,"packet",work=work["work"],receiver=A)
        run=co(x.writer,"claim",**work,receiver=A)
    else:
        action=x.approve()
    call(x.owner,"session.archive",id=src["id"],version=src["version"])
    assert x.view()["state"]=="revoked"
    assert {r["state"] for r in co(x.owner,"list",project=x.project)["items"]}=={"active","revoked"}
    if phase=="active":
        assert C.scalar(x.owner.db,"SELECT status FROM co_runs WHERE id=?",(run["id"],))=="cancelled"
        assert packet["copy"]["id"] in [i["id"] for i in call(x.writer,"context.pending",receiver=A)["items"]]
    else:
        assert C.scalar(x.owner.db,"SELECT state FROM co_actions WHERE id=?",(action["action"],))=="cancelled"
        with denied():
            co(x.owner,"execute",**action)
        assert x.progress()==0
