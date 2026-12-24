"""Local files + client + MCP HTTP + real role checks. No external provider or account."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

import pytest
from fastapi.testclient import TestClient

from conftest import C
from test_collab_flow import Case, co
from server.app import app
from server import access, auth
from bridge import edone_bridge as b, edone_collab as cli, edone_native as native, edone_visible as src

WINDOW = dict(window_tokens=16000, used_tokens=2000, reserve_tokens=1800)
SCOPE = ["context.pending","context.receipt","collab.get","collab.capabilities","collab.list","collab.packet","collab.claim",
         "collab.submit","collab.signal","session.get","project.get","kb.read","session.register"]


class Endpoint(b.Client):
    def __init__(self, c, permissions=SCOPE):
        super().__init__()
        self.http = TestClient(app, base_url="https://"+auth.HOSTS["mcp"])
        grant = access.issue(c, "collab-test", permissions, 1)
        self.http.headers.update({"Authorization":"Bearer "+grant["token"]})
        self.token_id = grant["id"]
        self.drop = set()

    def post(self, msg):
        reply = self.http.post(self.path, json=msg)
        if msg["method"]=="tools/call":
            name = msg["params"].get("arguments",{}).get("name")
            if msg["params"]["name"]=="edone.write" and name in self.drop and reply.status_code==200 and not reply.json()["result"].get("isError"):
                self.drop.remove(name)
                raise b.BridgeError("应答丢失")
        return None if reply.status_code==202 else reply.json()


@pytest.fixture
def local(users, monkeypatch, tmp_path):
    monkeypatch.setenv("EDONE_SYNC_DIR",str(tmp_path/"private"))
    case = Case(users)
    case.issue()
    return case, Endpoint(case.writer)


def new(local):
    case, client = local
    desk = cli.Desk(client)
    plan = desk.plan(case.key["id"],"proposal","方案端",window=WINDOW)
    return desk.load(plan["ticket"]), plan


def test_bridge_uses_http_for_exact_preview_and_replay(local, tmp_path):
    case, client = local
    desk, plan = new(local)
    packet = Path(plan["file"]).read_text(encoding="utf-8")
    assert "首稿" not in packet and "按发货日" in packet and not case.view()["expenses"]["attempts"]
    assert plan["omitted"]==[2] and plan["projection"]==b.sha(packet)
    with pytest.raises(b.BridgeError):
        desk.claim("a"*64)
    client.drop.add("collab.claim")
    with pytest.raises(b.BridgeError, match="丢失"):
        desk.claim(plan["projection"])
    reopened = cli.Desk(client).load(plan["ticket"])
    assert reopened.claim(plan["projection"])["status"]=="running"
    assert case.view()["expenses"]["attempts"] == 1
    assert reopened.reread()["slot"]=="proposal"
    assert not cli.Desk(Endpoint(case.writer)).load(plan["ticket"]).reconcile()["bound"]
    client.drop.add("collab.signal")
    with pytest.raises(b.BridgeError, match="丢失"):
        reopened.signal("waiting_input")
    assert reopened.reconcile()["status"]=="waiting_input"
    reopened.signal("running")
    target = tmp_path/"manual.md"
    target.write_bytes(b"MX-02")
    assert reopened.inspect(target)[1]["missing_terms"] == [2]
    target.write_bytes("MX-02 待核".encode())
    info = reopened.inspect(target)[1]
    client.drop.add("collab.submit")
    with pytest.raises(b.BridgeError, match="丢失"):
        reopened.submit(info["content_sha"], "人工核对", filename=target, native_id="native-01")
    assert reopened.reconcile()["status"]=="submitted"
    with pytest.raises(b.BridgeError):
        reopened.submit(info["content_sha"], "不重复", filename=target,native_id="native-01")
    case.submit("demo")
    case.review()
    assert case.view()["state"]=="waiting"


class Engine:
    def __init__(self, host="Claude Code", fail=False):
        self.host,self.fail,self.calls=host,fail,[]

    def check(self):
        return {"host":self.host, "credential":True, "version":"fixture"}

    def launch(self, message, resume=None):
        self.calls.append((message,resume))
        if self.fail:
            raise b.BridgeError("客户端中断")
        return dict(native="sample-run-01", text="样例 MX-02 待核\n", reported=100)


def test_model_opt_in_exact_digest_and_separate_submission(local):
    case, _ = local
    desk, plan = new(local)
    desk.claim(plan["projection"])
    engine = Engine()
    for confirm,enable in [(plan["projection"],False),("bad",True)]:
        with pytest.raises(b.BridgeError):
            desk.draft(confirm,allow_model=enable,engine=engine)
    assert not engine.calls
    r = desk.draft(plan["projection"], allow_model=True, engine=engine)
    assert engine.calls[0][0] == native.PREFIX+Path(plan["file"]).read_text(encoding="utf8")
    assert not r["submitted"] and desk.reconcile()["status"]=="running"
    with pytest.raises(b.BridgeError):
        desk.draft(plan["projection"],allow_model=True,engine=engine)
    with pytest.raises(b.BridgeError):
        desk.submit("a"*64,"错版")
    desk.submit(r["content_sha"],"已核对实际产物")
    assert len(engine.calls) == 1 and desk.reconcile()["status"]=="submitted"
    case.submit("demo")
    assert case.view()["state"]=="review"


def test_new_model_call_cannot_be_retried_after_unknown_outcome(local):
    desk, plan = new(local)
    desk.claim(plan["projection"])
    engine = Engine(fail=True)
    for _ in range(2):
        with pytest.raises(b.BridgeError):
            desk.draft(plan["projection"],allow_model=True,engine=engine)
    assert desk.reconcile()["status"]=="uncertain"
    assert len(engine.calls) == 1


@pytest.mark.parametrize("cause",["revoked","local","different_account","token"])
def test_stop_before_live_work(local,cause):
    case, client = local
    desk, plan = new(local)
    desk.claim(plan["projection"])
    if cause=="revoked":
        co(case.owner,"revoke",**case.key,reason="已撤回")
    elif cause=="local":
        Path(plan["file"]).write_bytes(b"{}")
    elif cause=="different_account":
        desk = cli.Desk(Endpoint(case.builder)).load(plan["ticket"])
    else:
        access.revoke_token(case.writer,client.token_id)
    engine = Engine()
    with pytest.raises(b.BridgeError):
        desk.draft(plan["projection"],allow_model=True,engine=engine)
    assert not engine.calls


def test_cli_meter_and_native_resume(local, tmp_path):
    case, client = local
    case.issue(proposal={**case.goal["proposal"],"host":"DSH"})
    desk, plan = new(local)
    desk.claim(plan["projection"])
    engine = Engine("DSH")
    desk.draft(plan["projection"],allow_model=True,engine=engine)
    followup = tmp_path/"followup.txt"
    followup.write_bytes("再核实签收".encode())
    meter=tmp_path/"meter.json"
    approved = plan["projection"]
    def resume():
        return desk.draft(approved,allow_model=True,engine=engine,followup=followup,meter=meter)
    for target, delta in [("wrong",0),("sample-run-01",-120)]:
        meter.write_text(json.dumps(dict(**WINDOW,target=target,updated=time.time()+delta)))
        with pytest.raises(cli.windowing.WindowError):
            resume()
    assert len(engine.calls)==1
    meter=desk.meter(WINDOW)["meter"]
    before = case.view()["expenses"]["reserved"]
    approved = desk.continuation(followup,meter)[1]["confirmation"]
    followup.write_bytes("更换补充".encode())
    with pytest.raises(b.BridgeError):
        resume()
    followup.write_bytes("再核实签收".encode())
    stale = b.compact(desk.state)
    r = resume()
    current = b.compact(desk.state)
    desk.state = json.loads(stale)
    assert desk.reconcile()["server_turn"]==2 and desk.state["turn"]==1
    with pytest.raises(b.BridgeError,match="轮次"):
        desk.submit(desk.state["content_sha"],"旧端提交上一轮草稿")
    with pytest.raises(b.BridgeError,match="轮次"):
        desk.signal("cancelled")
    desk.state=json.loads(current)
    with pytest.raises(b.BridgeError):
        resume()
    assert len(engine.calls) == 2
    assert case.view()["expenses"]["reserved"] == before + WINDOW["reserve_tokens"] + len(followup.read_bytes())
    assert engine.calls[1] == ("再核实签收","sample-run-01")
    assert r["used"]==200 and Path(r["file"]).name=="draft-2.txt"
    desk.submit(r["content_sha"],"同一会话接续")
    assert desk.reconcile()["bound"]
    assert cli.execute(cli.options().parse_args(["get",case.key["id"]]),client)["role"]=="worker"


def sample():
    return [{"type":"session","version":4,"id":"synthetic"},
            {"type":"user/message","data":{"source":{"kind":"user"},"role":"user","content":"原话  "}},
            {"type":"assistant/message","data":{"message":{"role":"assistant","content":[
                {"type":"text","text":"答复"},{"type":"text","text":"略","visible":False},
                {"type":"text","text":"略","channel":"tool_result"},{"type":"text","text":"略","phase":"redacted_thinking"}]}}},
            {"type":"assistant/message","data":{"hidden":True,"message":{"role":"assistant","content":"不应出现"}}},
            {"type":"user/message","data":{"source":{"kind":"user"},"role":"user","content":"纠偏"}}]


def test_local_prepare_hash_counts_and_no_overwrite(tmp_path):
    origin, dest = tmp_path/"a.jsonl", tmp_path/"review.json"
    rows = sample()
    origin.write_bytes("\r\n".join(map(json.dumps,rows+[rows[-1]])).encode())
    info = src.prepare(origin,dest,[2,3])
    entries = json.loads(dest.read_bytes())["events"]
    assert [r["kind"] for r in entries]==["user","assistant","correction","correction"]
    assert [r["text"] for r in entries]==["原话  ","答复","纠偏","纠偏"]
    assert info["counts"]["correction_count"]==2 and info["original_sha256"]==b.sha(origin.read_bytes())
    assert info["selected_sha256"]==b.sha(b.compact([[e["kind"],e["text"]] for e in entries]))
    with pytest.raises(src.history.HistoryError):
        src.prepare(origin,dest)


def test_dsh_complete_frame_and_short_read():
    zstd = pytest.importorskip("zstandard")
    raw = json.dumps(sample()).encode()
    enc = zstd.ZstdCompressor().compress
    assert src.unpack(enc(raw[:37])+enc(raw[37:])) == raw
    with pytest.raises(src.history.HistoryError):
        src.unpack(enc(raw)[:-1])


def test_import_codex_and_claude():
    m = lambda role,text:dict(type=role,sessionId="source",message=dict(role=role,content=text))
    claude=[m("user","原话"),{**m("user","跳过"),"isSidechain":True},m("assistant","答复")]
    entry=lambda role,content:dict(type="response_item",payload=dict(type="message",role=role,content=content))
    codex=[dict(type="session_meta",payload=dict(id="session-one")),
           entry("user","<environment_context>ignore</environment_context>"),
           entry("user","原话"),dict(type="event_msg",payload=dict(type="user_message",message="原话")),
           entry("assistant","答复")]
    for rows in (codex,claude):
        assert [e["text"] for e in src.convert(json.dumps(rows).encode())["events"]]==["原话","答复"]
    for bad in (codex[:-2],claude+[{**claude[-1],"sessionId":"different"}],
                codex+claude,sample()+sample(),[m("user","原话"),m("assistant",[dict(type="file")])]):
        with pytest.raises(src.history.HistoryError):
            src.convert(json.dumps(bad).encode())


def test_native_client_does_not_inherit_workspace_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("EDONE_MCP_TOKEN","local-test-only")
    monkeypatch.setenv("PRIVATE_WORKSPACE_VALUE","not-for-client")
    engine = native.Native("DSH",tmp_path/"client",binary=sys.executable,fixture="http://127.0.0.1:16003")
    env = engine.environment(True)
    assert "EDONE_MCP_TOKEN" not in env and "PRIVATE_WORKSPACE_VALUE" not in env
    assert env["DSH_PERMISSION_MODE"]=="read-only"
    with pytest.raises(b.BridgeError):
        engine.check()
    with pytest.raises(b.BridgeError):
        native.Native("DSH",tmp_path/"client",binary=sys.executable,fixture="https://external.invalid")
    with pytest.raises(b.BridgeError):
        native.parse_cli("Codex",b'{"type":"thread.started","thread_id":"fakeexample"}')


def test_stop_after_sibling_output_becomes_unusable(local):
    case, _ = local
    desk, plan = new(local)
    desk.claim(plan["projection"])
    case.submit("demo")
    C.dispatch(case.builder,"session.archive",dict(id=case.runs["demo"]["result"]["target"],version=1))
    engine = Engine()
    with pytest.raises(b.BridgeError):
        desk.draft(plan["projection"],allow_model=True,engine=engine)
    assert not engine.calls
    assert desk.signal("cancelled")["status"] == "cancelled"


def test_release_during_launch_handshake_stops_before_provider(local, monkeypatch):
    case, _ = local
    desk, plan = new(local)
    desk.claim(plan["projection"])
    original = desk.call
    def intervene(name,**params):
        value = original(name,**params)
        if name=="signal" and params.get("start"):
            co(case.owner,"release",**case.key,slot="proposal",attempt=1,reconciled=True)
        return value
    monkeypatch.setattr(desk,"call",intervene)
    engine=Engine()
    with pytest.raises(b.BridgeError):
        desk.draft(plan["projection"],allow_model=True,engine=engine)
    assert not engine.calls and desk.reconcile()["status"]=="released"


def test_local_result_survives_disconnection_after_generation(local, monkeypatch):
    _, client = local
    desk, plan = new(local)
    desk.claim(plan["projection"])
    engine = Engine()
    def offline(name,**params):
        if engine.calls:
            raise b.BridgeError("已断开")
        return client.call("collab."+name,**params)
    monkeypatch.setattr(desk,"call",offline)
    with pytest.raises(b.BridgeError,match="断开"):
        desk.draft(plan["projection"],allow_model=True,engine=engine)
    assert desk.state["phase"] == "unverified"
    back = cli.Desk(client).load(plan["ticket"])
    assert back.reconcile()["local"] == "draft"
    assert "待核" in back.inspect()[0]
    with pytest.raises(b.BridgeError):
        back.draft(plan["projection"],allow_model=True,engine=engine)
    assert len(engine.calls)==1
    back.submit(back.inspect()[1]["content_sha"],"离线回收后核对")


def test_copy_of_same_local_ticket_cannot_trigger_second_model_call(local):
    desk, plan = new(local)
    desk.claim(plan["projection"])
    state = b.compact(desk.state)
    engine = Engine()
    desk.draft(plan["projection"],allow_model=True,engine=engine)
    desk.state = json.loads(state)
    with pytest.raises(b.BridgeError,match="启动"):
        desk.draft(plan["projection"],allow_model=True,engine=engine)
    assert len(engine.calls)==1


@pytest.mark.parametrize("cause",["refreshable", "expired", "revoked"])
def test_review_uses_remaining_oauth_grant_not_expired_short_lived_access(local,cause):
    case, client = local
    desk, plan = new(local)
    desk.claim(plan["projection"])
    draft = desk.draft(plan["projection"],allow_model=True,engine=Engine())
    desk.submit(draft["content_sha"],"验证完成")
    db = case.owner.db
    now = C.now()
    C.insert(db, "oauth_clients", dict(id="test-refresh", name="测试", redirects="[]", method="none",
                                       grants="[]", scopes="[]", created=now, touched=now))
    C.insert(db, "oauth_grants", dict(id=client.token_id, client="test-refresh",resource="local",
                                      scope="test",issued=now-3601, valid_until=now+3600 if cause!="expired" else now-1))
    db.execute("UPDATE tokens SET expires=?,revoked=? WHERE id=?",
               (now-1, now if cause=="revoked" else None,client.token_id))
    with pytest.raises(b.BridgeError):
        desk.reconcile()
    if cause=="refreshable":
        case.submit("demo")
        case.review()
        assert case.view()["effective"]=="waiting"
    else:
        assert case.view()["effective"]=="blocked"
        with pytest.raises(C.Problem):
            case.claim("demo")


def test_start_lost_ack_reports_both_turns_and_never_repeats(local):
    case, client = local
    desk, plan = new(local)
    desk.claim(plan["projection"])
    engine=Engine()
    client.drop.add("collab.signal")
    with pytest.raises(b.BridgeError, match="丢失"):
        desk.draft(plan["projection"],allow_model=True,engine=engine)
    reopened=cli.Desk(client).load(plan["ticket"])
    status=reopened.reconcile()
    assert status["turn"]==0 and status["server_turn"]==1 and "不要重发" in status["notice"]
    with pytest.raises(b.BridgeError, match="轮次"):
        reopened.draft(plan["projection"],allow_model=True,engine=engine)
    assert not engine.calls
    co(case.owner,"release",**case.key,slot="proposal",attempt=1,reconciled=True)
    assert reopened.reconcile()["status"]=="released"
