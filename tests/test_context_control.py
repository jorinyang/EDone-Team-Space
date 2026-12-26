"""Test both the durable control queue and the local adapter. Uses no real account."""
from pathlib import Path

import pytest

from conftest import C, call
from test_bridge import Local
from test_collab_bridge import WINDOW, SCOPE, Endpoint, Engine
from test_collab_flow import Case, co, denied
from bridge import edone_bridge as b, edone_collab as cli

SINK = "a"*64
OTHER = "b"*64


def setup_pair(users):
    owner, actor, _ = users
    common = dict(agent="Codex",device="核对设备",mode="handoff")
    sid = call(owner,"session.register",title="内部材料",alias="alpha",body="第六课暂定90分钟",**common)["id"]
    call(owner,"session.publish",id=sid,version=1,confirm_team=True)
    target = call(actor,"session.register",title="排课",alias="beta",body="计划",**common)["id"]
    edge = call(actor,"context.attach",source=sid,target=target,version=1)["id"]
    return owner,actor,sid,target,edge


def test_durable_per_receiver_commit_order_and_regrant(users):
    owner,actor,sid,target,edge = setup_pair(users)
    for sink in [SINK,SINK,OTHER]:
        call(actor,"context.inbox",target=target,receiver=sink)
    with pytest.raises(RuntimeError), C.transaction(owner.db):
        call(owner,"session.unpublish",id=sid)
        raise RuntimeError("rollback")
    assert not call(actor,"context.pending",receiver=SINK)["items"]
    call(owner,"session.unpublish",id=sid)
    assert call(owner,"context.removals")["counts"]=={"queued":2}
    command, = call(actor,"context.pending",receiver=SINK)["items"]
    assert command["op"]=="REMOVE_CONTEXT" and command["ref"]==edge and "移除" in command["instruction"]
    assert "90分钟" not in str(command) and SINK not in str(command)
    params=dict(receiver=SINK,id=command["id"],seq=command["seq"],generation="one")
    for who,diff in [(owner,{}),(actor,{"receiver":OTHER}),(actor,{"seq":9999})]:
        with denied():
            call(who,"context.receipt",status="received",**{**params,**diff})
    with denied(409):
        call(actor,"context.receipt",status="removed",**params)
    call(actor,"context.receipt",status="received",**params)
    with denied(409):
        call(actor,"context.receipt",status="removed",residual="in_flight",**params)
    call(actor,"context.receipt",status="blocked",residual="io_error",**params)
    assert call(owner,"context.removals")["counts"]=={"queued":1,"blocked":1}
    call(actor,"context.receipt",status="received",**params)
    call(actor,"context.receipt",status="removed",cleared=1,**params)
    assert call(actor,"context.receipt",status="received",**params)["status"]=="removed"
    assert not call(actor,"context.pending",receiver=SINK)["items"]
    call(owner,"session.publish",id=sid,version=1,confirm_team=True)
    again=call(actor,"context.attach",source=sid,target=target,version=1)["id"]
    assert again!=edge
    call(actor,"context.inbox",target=target,receiver=SINK)
    call(actor,"context.receipt",status="removed",**params)
    assert call(actor,"context.pull",id=again)["body"]=="第六课暂定90分钟"


def test_sync_clears_old_projection_and_records_receipt(users,tmp_path):
    owner,actor,sid,target,edge=setup_pair(users)
    client=Local(actor)
    snap=b.sync(client,target,folder=tmp_path,window=WINDOW)
    active=Path(snap["file"])
    assert "90分钟" in active.read_text(encoding="utf8")
    call(owner,"session.unpublish",id=sid)
    result=b.sync(client,target,folder=tmp_path,window=WINDOW)
    fresh=active.read_text(encoding="utf8")
    assert "REMOVE_CONTEXT" in fresh and "90分钟" not in fresh and result["removals"]
    assert call(owner,"context.removals")["counts"]=={"removed":1}
    assert not b.sync(client,target,folder=tmp_path,window=WINDOW)["removals"]


@pytest.fixture
def managed(users,tmp_path,monkeypatch):
    monkeypatch.setenv("EDONE_SYNC_DIR",str(tmp_path/"managed"))
    case=Case(users)
    case.issue()
    client=Endpoint(case.writer,SCOPE)
    desk=cli.Desk(client)
    preview=desk.plan(case.key["id"],"proposal","测试设备",window=WINDOW)
    assert preview["managed"]
    return case,client,desk,preview


def test_preview_without_claim_and_lost_ack(managed,monkeypatch):
    case,client,desk,preview=managed
    co(case.owner,"revoke",**case.key,reason="停止")
    assert call(case.owner,"context.removals")["counts"]=={"queued":1}
    old=client.call
    def drop(name,**kwargs):
        if name=="context.receipt" and kwargs.get("status")=="removed":
            raise b.BridgeError("模拟离线")
        return old(name,**kwargs)
    monkeypatch.setattr(client,"call",drop)
    with pytest.raises(b.BridgeError,match="离线"):
        desk.check_control()
    assert not Path(preview["file"]).exists() and (desk.home/"REMOVAL.md").is_file()
    assert call(case.owner,"context.removals")["counts"]=={"received":1}
    monkeypatch.setattr(client,"call",old)
    reopened=cli.Desk(client).load(preview["ticket"])
    assert reopened.check_control(report=True)["removed"]
    assert call(case.owner,"context.removals")["counts"]=={"removed":1}
    with pytest.raises(b.BridgeError):
        reopened.claim(preview["projection"])


def test_local_failure_freezes_old_ticket_and_requires_retry(managed,monkeypatch):
    case,client,desk,preview=managed
    desk.claim(preview["projection"])
    engine=Engine()
    desk.draft(preview["projection"],allow_model=True,engine=engine)
    co(case.owner,"revoke",**case.key,reason="停止")
    with monkeypatch.context() as patch:
        patch.setattr(desk,"clear_copy",lambda _:(_ for _ in ()).throw(OSError()))
        with pytest.raises(b.BridgeError,match="清理受阻"):
            desk.reconcile()
        with pytest.raises(b.BridgeError):
            desk.original()
    assert call(case.owner,"context.removals")["counts"]=={"blocked":1}
    assert desk.check_control(report=True)["removed"]
    assert not list(desk.home.glob("draft*")) and not (desk.home/"packet.json").exists()
    assert "native" not in desk.state and "handle" not in desk.state


def test_late_reply_never_enters_working_directory(managed):
    case,client,desk,preview=managed
    desk.claim(preview["projection"])
    class Late(Engine):
        def launch(self,*args,**kwargs):
            co(case.owner,"revoke",**case.key,reason="在途撤回")
            return super().launch(*args,**kwargs)
    with pytest.raises(b.BridgeError,match="REMOVE_CONTEXT"):
        desk.draft(preview["projection"],allow_model=True,engine=Late())
    assert not list(desk.home.glob("*.txt"))
    assert not (desk.home/"packet.json").exists()
    assert case.view()["effective"]=="revoked"
    assert call(case.owner,"context.removals")["counts"]=={"removed":1}


def test_result_withdrawal_and_external_pack_do_not_claim_deletion(users):
    case=Case(users)
    case.issue(review_export=True)
    first=case.submit()
    case.submit("demo")
    view=co(case.reviewer,"get",id=case.key["id"],receiver=SINK)
    co(case.reviewer,"review_pack",**case.key,seal=view["seal"],confirmed=True)
    co(case.writer,"withdraw",**case.key,slot="proposal",output=first["id"])
    cmds=call(case.reviewer,"context.pending",receiver=SINK)["items"]
    assert [(x["kind"],x["slot"]) for x in cmds]==[("result","proposal")]
    assert "unconfirmed" in call(case.owner,"context.removals")["counts"]
    assert not call(case.other,"context.removals")["items"]


def test_archive_processed_before_destination_or_meter_checks(users,tmp_path):
    owner,actor,sid,target,edge=setup_pair(users)
    client=Local(actor)
    snap=b.sync(client,target,folder=tmp_path,window=WINDOW)
    call(actor,"session.archive",id=target,version=1)
    with pytest.raises(b.BridgeError):
        b.sync(client,target,folder=tmp_path)
    assert "90分钟" not in Path(snap["file"]).read_text(encoding="utf8")
    assert call(owner,"context.removals")["counts"]=={"removed":1}
    assert "REMOVE_CONTEXT" in (Path(snap["file"]).parent/"REMOVAL.md").read_text(encoding="utf8")


def test_released_attempt_does_not_clean_next_preview(managed):
    case,client,desk,preview=managed
    desk.claim(preview["projection"])
    co(case.owner,"release",**case.key,slot="proposal",attempt=1,reconciled=True)
    fresh=cli.Desk(client)
    new=fresh.plan(case.key["id"],"proposal","测试设备",window=WINDOW)
    assert desk.check_control(report=True)["removed"]
    assert Path(new["file"]).is_file()
    assert not fresh.check_control(report=True)["removed"]


def test_knowledge_withdrawal_reaches_preview(managed):
    case,client,desk,preview=managed
    call(case.owner,"kb.withdraw",id="kd_1",confirm=True)
    assert desk.check_control(report=True)["removed"]
    assert not Path(preview["file"]).exists()


def test_disconnect_after_response_isolated_and_resumed_once(managed,monkeypatch):
    case,client,desk,preview=managed
    desk.claim(preview["projection"])
    engine=Engine()
    old=client.call
    def offline(name,**args):
        if engine.calls:
            raise b.BridgeError("断网")
        return old(name,**args)
    monkeypatch.setattr(client,"call",offline)
    with pytest.raises(b.BridgeError):
        desk.draft(preview["projection"],allow_model=True,engine=engine)
    assert not (desk.home/"draft-1.txt").exists()
    assert (desk.home/"held-1.txt").exists()
    monkeypatch.setattr(client,"call",old)
    assert desk.reconcile()["local"]=="draft"
    assert (desk.home/"draft-1.txt").exists() and len(engine.calls)==1


def test_correct_device_and_delayed_attempt_notice(users):
    x=Case(users)
    x.issue()
    _,params=x.offer()
    def claim(device):
        work=dict(params["work"],device=device)
        packet=co(x.writer,"packet",receiver=SINK,work=work)
        receipt=packet["receipt"]
        attempt=co(x.writer,"claim",receiver=SINK,work=work,proof=packet["proof"],projection=receipt["projection"],
                   pins=receipt["pins"],confirmed=True,handle=C.key("h_"))
        return packet["copy"]["id"],attempt["attempt"]
    old=co(x.writer,"packet",receiver=SINK,work=params["work"])["copy"]["id"]
    before,attempt=claim("新设备")
    assert old!=before
    co(x.owner,"release",**x.key,slot="proposal",attempt=attempt,reconciled=True)
    new,number=claim("新设备")
    assert new!=before and number==2
    remove,=call(x.writer,"context.pending",receiver=SINK)["items"]
    assert remove["id"]==before
    co(x.owner,"stop_run",**x.key,slot="proposal",attempt=2,confirmed=True)
    assert not co(x.writer,"capabilities",project=x.project,task=x.key["id"])["ready"]
    assert {c["id"] for c in call(x.writer,"context.pending",receiver=SINK)["items"]}=={before,new}


def test_old_native_scope_cannot_open_unmanaged_packet(users,tmp_path,monkeypatch):
    monkeypatch.setenv("EDONE_SYNC_DIR",str(tmp_path/"sync"))
    case=Case(users)
    case.issue()
    client=Endpoint(case.writer,[s for s in SCOPE if not s.startswith("context.")])
    with pytest.raises(b.BridgeError,match="context.pending"):
        cli.Desk(client).plan(case.key["id"],"proposal","原执行端",window=WINDOW)
    assert not list(tmp_path.rglob("packet.json"))


@pytest.mark.parametrize("operation",["archive","stop_run","release","detach","revoke"])
def test_reread_in_another_view_is_bound_to_same_execution(users,operation):
    x=Case(users)
    x.issue()
    _,args=x.offer()
    first=co(x.writer,"packet",work=args["work"],receiver=SINK)
    run=co(x.writer,"claim",**args,receiver=SINK)
    lease=dict(id=run["id"],revision=x.key["revision"],attempt=run["attempt"],seq=1,handle=args["handle"])
    second=co(x.writer,"packet",work=args["work"],receiver=OTHER,lease=lease)
    assert first["copy"]["id"]!=second["copy"]["id"] and first["text"]==second["text"]
    if operation=="archive":
        call(x.writer,"session.archive",id=run["target"],version=1)
    elif operation=="stop_run":
        co(x.owner,operation,**x.key,slot="proposal",attempt=1,confirmed=True)
    elif operation=="release":
        co(x.owner,operation,**x.key,slot="proposal",attempt=1,reconciled=True)
    else:
        co(x.owner,"revoke",**x.key,reason="本地复验",slot="proposal" if operation=="detach" else None)
    for sink,packet in ((SINK,first),(OTHER,second)):
        command,=call(x.writer,"context.pending",receiver=sink)["items"]
        assert command["id"]==packet["copy"]["id"]
        with denied():co(x.writer,"packet",work=args["work"],receiver=sink,lease=lease)


@pytest.mark.parametrize("failure", ["received", "clear", "removed"])
def test_failed_copy_does_not_block_other_receipts_or_pages(failure):
    commands = [dict(op="REMOVE_CONTEXT", id=f"cp_{n:020x}", ref="bk_scope", seq=n) for n in range(1, 54)]
    cleared, completed, blocked = [], set(), set()

    class Endpoint:
        def call(self, name, **params):
            if name == "context.pending":
                page = [x for x in commands if x["seq"] > params["after"] and x["seq"] not in completed]
                return dict(items=page[:50], next=page[49]["seq"] if len(page)>50 else None)
            assert name == "context.receipt"
            n, status = params["seq"], params["status"]
            if n == 1 and failure == status:
                raise b.BridgeError("模拟离线")
            if status == "removed":
                completed.add(n)
            if status == "blocked":
                blocked.add(n)
            return dict(status=status)

    def clean(item):
        cleared.append(item["seq"])
        if item["seq"] == 1 and failure == "clear":
            raise OSError()
        return 1, "external_history"

    client = Endpoint()
    with pytest.raises(b.BridgeError):
        b.apply_removals(client, SINK, b.removal_batch(client, SINK), clean)
    assert cleared == list(range(1,54)) and completed == set(range(2,54))
    assert blocked == ({1} if failure == "clear" else set())
    assert b.removal_batch(client, SINK) == commands[:1]
    failure = None
    b.apply_removals(client, SINK, b.removal_batch(client, SINK), clean)
    assert not b.removal_batch(client, SINK) and cleared.count(1) == 2


@pytest.mark.parametrize("by_owner", [True, False])
def test_independent_active_run_can_be_stopped_after_peer_withdrawal(users, by_owner):
    case = Case(users)
    case.issue()
    _, args = case.offer("demo")
    worker = case.builder
    packet = co(worker, "packet", work=args["work"], receiver=SINK)
    claim = co(worker, "claim", **args, receiver=SINK)
    lease = dict(id=claim["id"], revision=1, attempt=1, seq=1, handle=args["handle"])
    first = case.submit()
    co(case.writer, "withdraw", **case.key, slot="proposal", output=first["id"])
    assert case.view()["state"] == "blocked"
    with denied(409):
        co(worker, "signal", lease=lease, status="running")
    assert not call(worker, "context.pending", receiver=SINK)["items"]
    if by_owner:
        co(case.owner, "stop_run", **case.key, slot="demo", attempt=1, confirmed=True)
    else:
        co(worker, "signal", lease=lease, status="cancelled")
    command, = call(worker, "context.pending", receiver=SINK)["items"]
    assert command["id"] == packet["copy"]["id"] and command["slot"] == "demo"
    assert command["op"] == "REMOVE_CONTEXT"
    with denied(409):
        co(worker, "signal", lease=lease, status="running")
