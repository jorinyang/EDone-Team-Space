"""Immutable sections, progressive MCP loading, bounded handoffs and revocation."""
import pytest

from conftest import C, call
from server import journal
from test_bridge import Local
from test_collab_flow import denied
from bridge import edone_bridge as bridge

WINDOW=dict(window_tokens=32000,used_tokens=1200)
A,B="a"*64,"b"*64


def start(owner):
    return call(owner,"memory.start",title="课表",goal="核对第六课时长")


def append(owner,b,kind,text,**params):
    return call(owner,"memory.record",id=b["id"],head=b["head"],kind=kind,text=text,**params)


def share(owner,b,who,parts,role="execute",**kwargs):
    args=dict(id=b["id"],head=b["head"],recipient=who.uid,parts=parts,role=role,**kwargs)
    snap=call(owner,"memory.preview",**args,receiver=A)
    return call(owner,"memory.share",**args,proof=snap["proof"],confirmed=True)


def read(actor,b,part,sink=None,**params):
    return call(actor,"memory.section",id=b["id"],head=b["head"],part=part["part"],sha=part["sha"],
                receiver=sink,**params)


def test_incremental_files_timer_and_retry(users,monkeypatch):
    owner,other,_=users
    t=C.now()
    monkeypatch.setattr(journal,"now",lambda:t)
    b=start(owner)
    assert b["saved"]==b["head"]==1
    params=dict(id=b["id"],head=1,kind="note",text="准备备用讲义")
    a=C.dispatch(owner,"memory.record",params,"sample_event_01")
    assert a==C.dispatch(owner,"memory.record",params,"sample_event_01")
    assert a["saved"]==1 and a["head"]==2
    with denied(409):call(owner,"memory.record",**params)
    with denied(404):call(other,"memory.index",id=b["id"])
    t+=299
    assert call(owner,"memory.index",id=b["id"])["pending"]==1
    t+=1
    assert call(owner,"memory.books")["items"][0]["saved"]==2
    b=a
    for i in range(5):
        b=append(owner,b,"assistant",f"旧记录{i}")
    assert b["saved"]==b["head"]==7
    idx=call(owner,"memory.index",id=b["id"],limit=1)
    assert idx["total"]==3 and idx["next"]==1 and idx["items"][0]["reason"]=="turns"
    item=idx["items"][0]
    first=read(owner,b,item,limit=8)
    second=read(owner,b,item,offset=first["next"])
    assert C.digest(first["body"]+second["body"])==item["sha"]
    assert first["uri"]==item["uri"] and first["uri"].startswith("edone://memory/")
    b=append(owner,b,"decision","按课程划分任务")
    assert b["saved"]==b["head"]
    with denied(409):call(owner,"memory.index",id=b["id"],offset=1,head=idx["head"])
    for _ in range(2):
        call(owner,"memory.checkpoint",id=b["id"],head=b["head"])
    assert call(owner,"memory.index",id=b["id"])["total"]==4


def test_corrupt_block_and_visible_content_only(users):
    owner=users[0]
    b=start(owner)
    with denied(422):append(owner,b,"analysis","内部思考")
    with denied(422):append(owner,b,"note","access_token="+"t"*30)
    with denied(422):append(owner,b,"constraint"," " * 4)
    with denied(422):append(owner,b,"constraint","全文"*630)
    item=call(owner,"memory.index",id=b["id"])["items"][0]
    with denied(409):read(owner,b,dict(item,sha="0"*64))
    (C.STATE/"journals"/b["id"]/"sections"/item["sha"]).write_bytes(b"damaged")
    with pytest.raises(C.Problem,match="校验失败") as broken:
        read(owner,b,item)
    assert broken.value.status==503


def test_mcp_real_legacy_reference_progressive_without_full_download(users):
    owner,actor,_=users
    source,client=Local(owner),Local(actor)
    common=dict(device="虚构电脑",agent="Codex",mode="handoff")
    text="第六课材料\n"+"材料样例"*10500
    sid=source.call("session.register",title="课程",alias="sample-material",body=text,**common)["id"]
    source.call("session.publish",id=sid,version=1,confirm_team=True)
    target=client.call("session.register",title="核对",alias="plan",body="待办",**common)["id"]
    edge=client.call("context.attach",source=sid,target=target,version=1)["id"]
    assert client.call("context.pull",id=edge,limit=1,window=WINDOW)["state"]=="needs_local_compaction"
    assert client.call("memory.index",id=edge)["state"]=="needs_window"
    idx=client.call("memory.index",id=edge,receiver=A,window=WINDOW,limit=1)
    assert idx["total"]>3 and len(C.dump(idx).encode())<len(text.encode())//10
    row=idx["items"][0]
    params=dict(id=edge,head=idx["head"],part=row["part"],sha=row["sha"],receiver=A)
    small=client.call("memory.section",**params,window=dict(window_tokens=4096,used_tokens=1800))
    assert small["state"]=="needs_local_compaction" and "body" not in small
    r=client.call("memory.section",**params,window=WINDOW,limit=900)
    assert r["state"]=="ready" and len(r["body"])<=900
    assert not client.call("context.inbox",target=target)["active"][0]["ack"]
    source.call("session.unpublish",id=sid)
    with pytest.raises(bridge.BridgeError):client.call("memory.section",**params,window=WINDOW)
    command,=client.call("context.pending",receiver=A)["items"]
    assert command["op"]=="REMOVE_CONTEXT" and command["ref"]==edge


def test_forwarding_subset_recipient_expiry_no_execution_or_asset_authority(users):
    owner,actor,reviewer=users
    b=append(owner,start(owner),"decision","预备90分钟")
    b=append(owner,b,"correction","改为45分钟",replaces=2)
    b=append(owner,b,"handoff","不转交的内部记录")
    g=share(owner,b,actor,[2],hours=1,forward=True,brief="只核对课时")
    with denied():call(reviewer,"memory.index",id=g["id"],receiver=B)
    with denied():call(actor,"memory.index",id=g["id"])
    idx=call(actor,"memory.index",id=g["id"],receiver=A)
    assert idx["total"]==1 and "改为45分钟" in str(idx["pins"]) and "内部记录" not in str(idx)
    assert read(actor,g,idx["items"][0],A)["changed"][0]["replaced_by"]==3
    hidden=call(owner,"memory.index",id=b["id"])["items"][0]
    with denied():read(actor,g,hidden,A)
    with denied():share(actor,g,reviewer,[4],role="review")
    with denied():share(actor,g,reviewer,[2],role="review",forward=True)
    child=share(actor,g,reviewer,[2],role="review",hours=48)
    assert child["expires"]==g["expires"]
    other=call(reviewer,"memory.index",id=child["id"],receiver=B)
    assert other["role"]=="review" and "内部记录" not in str(other)
    assert call(reviewer,"memory.incoming")["items"][0]["id"]==child["id"]
    assert C.scalar(owner.db,"SELECT count(*) FROM co_runs")==0
    assert C.scalar(owner.db,"SELECT count(*) FROM co_actions")==0
    stopped=call(owner,"memory.revoke",id=g["id"],head=g["head"],confirmed=True)
    assert stopped["stopped"]==2 and call(owner,"context.removals")["counts"]=={"queued":2}
    assert call(actor,"context.removals")["counts"]=={"queued":1}
    for person,ref,nonce in ((actor,g,A),(reviewer,child,B)):
        with denied(404):call(person,"memory.index",id=ref["id"],receiver=nonce)
        cmd,=call(person,"context.pending",receiver=nonce)["items"]
        assert cmd["ref"]==ref["id"] and "45分钟" not in str(cmd)
        assert not call(person,"memory.incoming")["items"]


def test_correction_withdrawal_never_revives_superseded_value(users):
    owner,actor,_=users
    b=append(owner,start(owner),"constraint","90分钟")
    old=share(owner,b,actor,[2])
    call(actor,"memory.index",id=old["id"],receiver=A)
    b=append(owner,b,"correction","45分钟",replaces=2)
    assert call(actor,"context.pending",receiver=A)["items"][0]["reason"]=="correction"
    after=call(owner,"memory.index",id=b["id"])
    assert "90分钟" not in str(after) and after["items"][1]["superseded"]==[2]
    assert "90分钟" in read(owner,b,after["items"][1])["body"]
    new=share(owner,b,actor,[3])
    snap=call(actor,"memory.index",id=new["id"],receiver=B)
    assert "90分钟" not in str(snap["pins"])
    call(owner,"memory.retract",id=b["id"],head=3,seq=3,confirmed=True)
    current=call(owner,"memory.index",id=b["id"])
    assert "待核实" in str(current["pins"])
    assert not any(value in str(current["pins"]) for value in ["90分钟","45分钟"])
    assert "45分钟" not in str(current)
    with denied(404):read(actor,new,snap["items"][0],B)
    assert call(actor,"context.pending",receiver=B)["items"][0]["reason"]=="retracted"


def test_disclosure_snapshot_cannot_change_after_preview(users):
    owner,actor,reviewer=users
    b=start(owner)
    data=dict(id=b["id"],head=1,role="execute",parts=[1],recipient=actor.uid)
    proof=call(owner,"memory.preview",**data)["proof"]
    for changed in (dict(forward=True),dict(brief="增加内容"),dict(recipient=reviewer.uid)):
        with denied(409):
            call(owner,"memory.share",**{**data,**changed},proof=proof,confirmed=True)
    g=share(owner,b,actor,[1])
    call(actor,"memory.index",id=g["id"],receiver=A)
    call(owner,"memory.close",id=b["id"],head=1,confirmed=True)
    assert not call(owner,"memory.books")["items"]
    assert call(actor,"context.pending",receiver=A)["items"]


def transcript(*events):
    kinds = [x[0] for x in events]
    return dict(input_count=kinds.count("user")+kinds.count("correction"),
                correction_count=kinds.count("correction"),output_count=kinds.count("assistant"),
                milestone_count=kinds.count("milestone"),events=[dict(kind=k,text=t) for k,t in events])


def original(owner):
    result=call(owner,"session.register",title="第一组",
                process=transcript(("user","完成课程备课"),("tool_result","省略的中间输出"),("assistant","课表草案")))
    return {k:result[k] for k in ("id","version","sha")}


def test_only_opted_in_visible_events_follow_and_revoke(users,monkeypatch):
    owner,receiver,_=users
    src=original(owner)
    assert not call(owner,"memory.books")["items"]
    with denied(404):call(receiver,"memory.follow",**src,confirmed=True)
    with denied(409):call(owner,"memory.follow",**src,confirmed=False)
    with denied(409):call(owner,"memory.follow",**dict(src,sha="0"*64),confirmed=True)
    b=call(owner,"memory.follow",**src,confirmed=True)
    assert b==call(owner,"memory.follow",**src,confirmed=True)
    assert b["head"]==2 and "省略" not in str(call(owner,"memory.index",id=b["id"]))
    assert call(owner,"session.get",id=src["id"])["memory"]["book"]==b["id"]
    g=share(owner,b,receiver,[2])
    call(receiver,"memory.index",id=g["id"],receiver=A)
    msg=dict(id=src["id"],version=1,title="第一组",
             process=transcript(("correction","设备清单改为双份"),("assistant","投影和纸质清单")))
    dispatched=C.dispatch(owner,"session.update",msg,"append_visible_01")
    assert dispatched==C.dispatch(owner,"session.update",msg,"append_visible_01")
    after=call(owner,"memory.index",id=b["id"])
    assert after["head"]==4 and after["follow"]["events"]==4 and after["pending"]==1
    assert after["pins"][-1]["text"]=="设备清单改为双份"
    assert call(receiver,"context.pending",receiver=A)["items"][0]["reason"]=="correction"
    monkeypatch.setattr(journal,"now",lambda:after["dirty_since"]+301)
    assert journal.due_files()==1 and journal.due_files()==0
    assert call(owner,"memory.index",id=b["id"])["pending"]==0
    call(owner,"memory.unfollow",id=b["id"],head=4,confirmed=True)
    call(owner,"session.update",id=src["id"],version=2,title="第一组",process=transcript(("user","仅保留在会话内")))
    idx=call(owner,"memory.index",id=b["id"])
    assert idx["head"]==4 and idx["follow"]["reason"]=="manual" and "仅保留在会话内" not in str(idx)
    g=share(owner,idx,receiver,[2])
    call(receiver,"memory.index",id=g["id"],receiver=B)
    call(owner,"session.archive",id=src["id"],version=3)
    assert call(receiver,"context.pending",receiver=B)["items"]
    with denied(404):call(owner,"memory.index",id=b["id"])


def test_inbound_reference_stops_copying_even_after_unlink(users):
    owner,other,_=users
    dst=original(owner)
    book=call(owner,"memory.follow",**dst,confirmed=True)
    origin=original(other)
    call(other,"session.publish",id=origin["id"],version=1,confirm_team=True)
    call(owner,"context.attach",source=origin["id"],target=dst["id"],version=1)
    call(other,"session.unpublish",id=origin["id"])
    with denied(409):call(owner,"memory.follow",**dst,confirmed=True)
    call(owner,"session.update",id=dst["id"],title="第一组",version=1,process=transcript(("user","外来资料的派生摘要")))
    page=call(owner,"memory.index",id=book["id"])
    assert page["follow"]["reason"]=="inbound" and page["head"]==2 and "派生摘要" not in str(page)


def test_private_file_cursor_changes_at_checkpoint(users):
    owner=users[0]
    b=start(owner)
    for i in range(10):
        b=append(owner,b,"decision","第 "+str(i+1)+" 条")
    b=append(owner,b,"assistant","待归段")
    idx=call(owner,"memory.index",id=b["id"],limit=10)
    args=dict(id=b["id"],head=b["head"],limit=10,offset=10,saved=idx["saved"])
    assert call(owner,"memory.index",**args)["items"][0]["part"]==1
    call(owner,"memory.checkpoint",id=b["id"],head=b["head"])
    with denied(409):call(owner,"memory.index",**args)
    assert call(owner,"memory.index",id=b["id"])["items"][0]["part"]==12


def test_meter_denial_does_not_issue_receipt_and_forward_preview_does(users):
    owner,member,peer=users
    b=start(owner)
    grant=share(owner,b,member,[1],forward=True)
    gid=grant["id"]
    client=Local(member)
    small=client.call("memory.index",id=gid,window=dict(window_tokens=4100,used_tokens=2000),receiver=A)
    assert small["state"]=="needs_local_compaction"
    assert call(owner,"memory.outgoing")["items"][0]["copies"]==0
    args=dict(id=gid,head=1,parts=[1],recipient=peer.uid,role="review")
    with denied():call(member,"memory.preview",**args)
    assert call(member,"memory.preview",**args,receiver=B)["snapshot"]["pins"]
    assert call(owner,"memory.outgoing")["items"][0]["copies"]==1
    call(owner,"memory.revoke",id=gid,head=1,confirmed=True)
    assert not client.call("context.pending",receiver=A)["items"]
    assert client.call("context.pending",receiver=B)["items"][0]["ref"]==gid
    assert client.call("memory.status",id=gid)["state"]=="unavailable"


@pytest.mark.parametrize("scope",["memory.record","memory.follow","session.get"])
def test_disabling_automatic_writes_stops_opted_in_session(users,scope):
    from server import access
    admin,owner,_=users
    src=original(owner)
    b=call(owner,"memory.follow",**src,confirmed=True)
    for grants in ({scope:False},{}):
        access.manage(admin,owner.uid,access.SetUser(role=owner.user["role"],active=True,grants=grants))
    call(owner,"session.update",id=src["id"],version=1,title="第一组",process=transcript(("user","新内容")))
    index=call(owner,"memory.index",id=b["id"])
    assert index["follow"]["reason"]=="permissions" and index["head"]==b["head"]


def test_source_pins_first_user_after_manual_note(users):
    owner,viewer,_=users
    sid=call(owner,"session.register",title="说明",body="手工交接")["id"]
    call(owner,"session.update",id=sid,version=1,title="说明",process=transcript(("user","复核设备数量")))
    call(owner,"session.publish",id=sid,version=2,confirm_team=True)
    dst=call(viewer,"session.register",title="我的会话",body="收到")["id"]
    eid=call(viewer,"context.attach",source=sid,target=dst,version=2)["id"]
    idx=call(viewer,"memory.index",id=eid,receiver=A)
    assert idx["pins"][0]["kind"]=="goal" and idx["pins"][0]["text"]=="复核设备数量"


def test_restore_keeps_revocations_and_valid_files_separate(users,tmp_path,monkeypatch):
    import sqlite3
    import shutil
    owner,member,_=users
    b=append(owner,start(owner),"decision","仅第二段交给此人")
    removed=share(owner,b,member,[1])
    valid=share(owner,b,member,[2])
    for g in (removed,valid):
        call(member,"memory.index",id=g["id"],receiver=A)
    call(owner,"memory.revoke",id=removed["id"],head=b["head"],confirmed=True)
    # A quiescent synthetic snapshot. Nothing is restored over the live test directory.
    restored=tmp_path/"test-restore"
    restored.mkdir()
    with sqlite3.connect(restored/"edone.sqlite") as snap:
        owner.db.backup(snap)
    snap.close()
    shutil.copytree(journal.STATE/"journals",restored/"journals")
    monkeypatch.setattr(C,"STATE",restored)
    monkeypatch.setattr(journal,"STATE",restored)
    with C.connection() as db:
        current=C.Context(db,dict(member.user))
        with denied(404):call(current,"memory.index",id=removed["id"],receiver=A)
        command,=call(current,"context.pending",receiver=A)["items"]
        assert command["ref"]==removed["id"]
        ok=call(current,"memory.index",id=valid["id"],receiver=A)
        assert "仅第二段" in read(current,ok,ok["items"][0],A)["body"]
        path=restored/"journals"/b["id"]/"sections"/ok["items"][0]["sha"]
        path.unlink()
        with pytest.raises(C.Problem) as failure:
            read(current,ok,ok["items"][0],A)
        assert failure.value.status==503


def test_failed_checkpoint_does_not_block_directory_or_background_queue(users,monkeypatch):
    owner=users[0]
    clock=C.now()
    monkeypatch.setattr(journal,"now",lambda:clock)
    books=[append(owner,start(owner),"note","一份私人记录") for _ in range(51)]
    ids=sorted(b["id"] for b in books)
    original=journal.load
    def missing(book,*args):
        if book!=ids[-1]:
            raise C.Problem(503,"模拟文件缺失")
        return original(book,*args)
    monkeypatch.setattr(journal,"load",missing)
    clock+=301
    assert journal.due_files()==0
    assert journal.due_files()==1
    page=call(owner,"memory.books",limit=2)
    assert page["items"][1]["unavailable"] and page["items"][0]["saved"]==2
    with pytest.raises(C.Problem) as denied_file:
        call(owner,"memory.index",id=ids[0])
    assert denied_file.value.status==503
    monkeypatch.setattr(journal,"load",original)
    clock+=121
    assert journal.due_files()==50 and journal.due_files()==0
    assert C.scalar(owner.db,"SELECT COUNT(*) FROM fm_retries")==0
    assert C.scalar(owner.db,"SELECT COUNT(*) FROM fm_parts")==102


def test_receipt_scope_disambiguates_same_actor_version_and_holder_exit(users):
    owner, actor, peer = users
    book = append(owner,start(owner),"decision","器材核对单")
    book = append(owner,book,"decision","报名清单")
    left = share(owner,book,actor,[2],forward=True,brief="器材")
    right = share(owner,book,actor,[3],brief="名单")
    child = share(actor,left,peer,[2],role="review",brief="下游备注")
    for person, ref, receiver in ((actor,left,A),(actor,right,A),(peer,child,B)):
        call(person,"memory.index",id=ref["id"],receiver=receiver)
    issued = {r["id"]:r for r in call(owner,"memory.outgoing")["items"]}
    assert issued[left["id"]]["parts"] == [2] and issued[right["id"]]["parts"] == [3]
    assert issued[child["id"]]["parent"] == left["id"]
    assert issued[left["id"]]["brief"] == "器材" and "下游备注" not in str(issued)
    assert {tuple(r["parts"]) for r in call(actor,"memory.incoming")["items"]} == {(2,),(3,)}
    # The holder can give up a specific grant without terminating the other.
    call(actor,"memory.revoke",id=left["id"],head=left["head"],confirmed=True)
    assert call(actor,"memory.index",id=right["id"],receiver=A)["total"] == 1
    assert not call(owner,"context.removals",ref=right["id"])["items"]
    call(owner,"memory.revoke",id=right["id"],head=right["head"],confirmed=True)
    report = call(owner,"context.removals",ref=left["id"])
    assert {r["ref"] for r in report["items"]} == {left["id"],child["id"]}
    assert report["counts"] == {"queued":2}
    assert call(owner,"context.removals",ref=child["id"])["counts"] == {"queued":1}
    assert not call(peer,"context.removals",ref=left["id"])["items"]
    assert not call(peer,"context.removals",direction="received",ref=left["id"])["items"]


def test_expiry_reaches_disconnected_receivers_once_without_waiting_for_a_poll(users,monkeypatch):
    from server import control
    owner, actor, _ = users
    book = append(owner,start(owner),"decision","器材核对单")
    ref = share(owner,book,actor,[2],hours=1)
    for sink in (A, B):
        call(actor,"memory.index",id=ref["id"],receiver=sink)
    monkeypatch.setattr(control,"now",lambda:ref["expires"])
    monkeypatch.setattr(journal,"now",lambda:ref["expires"])
    journal.due_files()
    journal.due_files()
    assert C.scalar(owner.db,"SELECT count(*) FROM cm_removals") == 2
    with denied():
        call(actor,"memory.index",id=ref["id"],receiver=A)
    for sink in (A, B):
        cmd, = call(actor,"context.pending",receiver=sink)["items"]
        assert cmd["reason"]=="expired" and cmd["stopped"]==ref["expires"]
