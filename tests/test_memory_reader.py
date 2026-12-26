"""No provider or live EDone account is used."""
import json

import pytest

from bridge import edone_bridge as bridge, edone_memory as memory, edone_window as windowing
from conftest import call
from test_bridge import Local
from test_file_memory import append, share, start


class Meter:
    available = True

    def read(self):
        return windowing.Budget(64000 if self.available else 4100, 2000)


def setup(users, tmp_path):
    owner, actor, _ = users
    book = append(owner, start(owner), "decision", "红色显示器归还服务台")
    grant = share(owner, book, actor, [2])
    notes = []
    reader = memory.Reader(Local(actor), grant["id"], "worker-1", Meter(), root=tmp_path, notify=notes.append)
    return owner, reader, notes, grant


def run(reader, name, **args):
    resp = memory.dispatch(reader, bridge.request("tools/call", dict(name="edone.memory_"+name, arguments=args)))
    assert not resp["result"]["isError"], resp
    return json.loads(resp["result"]["content"][0]["text"])


def test_one_ref_and_agent_scope(users, tmp_path):
    owner, reader, notes, grant = setup(users, tmp_path)
    assert len(memory.dispatch(reader, bridge.request("tools/list"))["result"]["tools"]) == 3
    assert memory.dispatch(reader, bridge.request("completions/create"))["error"]["code"] == -32601
    for args in ({"id":reader.ref}, {"receiver":"a"*64}, {"window":{}}, {"path":"arbitrary"}):
        with pytest.raises(bridge.BridgeError):
            reader.call("edone.memory_index", args)
    with pytest.raises(bridge.BridgeError):
        reader.call("context.receipt", {})
    with pytest.raises(bridge.BridgeError):
        memory.Reader(reader.client, "../invalid", "a", Meter(), root=tmp_path)
    reader.meter.available = False
    assert run(reader, "index")["state"] == "needs_local_compaction"
    reader.meter.available = True
    book = run(reader, "index")
    assert "copy" not in book and reader.receiver not in str(book)
    item, = book["items"]
    section = run(reader, "section", head=book["head"], part=item["part"], sha=item["sha"])
    assert "红色显示器" in section["body"]
    other = memory.Reader(reader.client, reader.ref, "worker-2", Meter(), root=tmp_path)
    run(other, "index")
    assert other.receiver != reader.receiver
    call(owner, "memory.revoke", id=grant["id"], head=grant["head"], confirmed=True)
    with pytest.raises(bridge.BridgeError, match="REMOVE_CONTEXT"):
        reader.check()
    assert call(owner, "context.removals")["counts"] == {"removed":1, "queued":1}
    with pytest.raises(bridge.BridgeError, match="REMOVE_CONTEXT"):
        reader.call("edone.memory_index", {})
    assert len(notes) == 1 and "立即停止" in notes[0]
    for path in reader.directory.glob("*"):
        assert "红色显示器" not in path.read_text(encoding="utf-8")
    after_restart = memory.Reader(reader.client, reader.ref, "worker-1", Meter(), root=tmp_path)
    with pytest.raises(bridge.BridgeError, match="REMOVE_CONTEXT"):
        after_restart.check()
    with pytest.raises(bridge.BridgeError, match="REMOVE_CONTEXT"):
        other.check()
    assert call(owner, "context.removals")["counts"] == {"removed":2}


def test_revoke_between_read_and_return_and_lost_ack(users, tmp_path):
    owner, reader, notes, grant = setup(users, tmp_path)
    item, = run(reader, "index")["items"]
    original = reader.client.call

    def race(tool, **args):
        data = original(tool, **args)
        if tool == "memory.section":
            assert "红色显示器" in data["body"]
            call(owner, "memory.revoke", id=grant["id"], head=grant["head"], confirmed=True)
        if tool == "context.receipt" and args["status"] == "received":
            raise bridge.BridgeError("模拟回执掉线")
        return data

    reader.client.call = race
    msg = bridge.request("tools/call", dict(name="edone.memory_section",
                         arguments=dict(head=grant["head"], part=item["part"], sha=item["sha"])))
    reply = memory.dispatch(reader, msg)["result"]
    assert reply["isError"] and "红色显示器" not in str(reply) and "REMOVE_CONTEXT" in str(reply)
    assert len(notes)==1 and reader.marker.exists()
    assert call(owner, "context.removals")["counts"] == {"received":1}
    reader.client.call = original
    with pytest.raises(bridge.BridgeError, match="REMOVE_CONTEXT"):
        reader.check()
    assert call(owner, "context.removals")["counts"] == {"removed":1}


def test_correction_freezes_old_agent_and_new_agent_reloads(users,tmp_path):
    owner=users[0]
    b=start(owner)
    client=Local(owner)
    old=memory.Reader(client,b["id"],"old",Meter(),root=tmp_path)
    assert run(old,"index")["head"]==1
    b=append(owner,b,"correction","时长调整为 45 分钟")
    with pytest.raises(bridge.BridgeError,match="REMOVE_CONTEXT"):old.check()
    new=memory.Reader(client,b["id"],"new",Meter(),root=tmp_path)
    assert run(new,"index")["pins"][-1]["text"]=="时长调整为 45 分钟"
    call(owner,"memory.close",id=b["id"],head=b["head"],confirmed=True)
    with pytest.raises(bridge.BridgeError,match="REMOVE_CONTEXT"):new.check()
    other=memory.Reader(client,b["id"],"fresh",Meter(),root=tmp_path)
    with pytest.raises(bridge.BridgeError,match="REMOVE_CONTEXT"):other.check()


def test_each_removed_revision_has_its_own_instruction_even_after_lost_ack(users,tmp_path):
    owner = users[0]
    book = start(owner)
    notes = []
    reader = memory.Reader(Local(owner),book["id"],"planner",Meter(),root=tmp_path,notify=notes.append)
    run(reader,"index")
    book = append(owner,book,"decision","仅用于核实的细节")
    run(reader,"index")
    append(owner,book,"correction","时长调整为 45 分钟")
    commands = bridge.removal_batch(reader.client, reader.receiver)
    assert len(commands) == 2
    old = reader.client.call

    def offline(tool, **kwargs):
        if tool == "context.receipt" and kwargs["id"] == commands[0]["id"] and kwargs["status"] == "removed":
            raise bridge.BridgeError("模拟离线")
        return old(tool, **kwargs)

    reader.client.call = offline
    with pytest.raises(bridge.BridgeError):
        reader.check()
    assert call(owner,"context.removals")["counts"] == {"received":1,"removed":1}
    reader.client.call = old
    with pytest.raises(bridge.BridgeError,match="REMOVE_CONTEXT"):
        reader.check()
    marker = reader.marker.read_text(encoding="utf-8")
    for cmd in commands:
        assert marker.count(cmd["instruction"]) == 1
        assert "\n".join(notes).count(cmd["instruction"]) == 1
    assert "仅用于核实" not in marker
    assert call(owner,"context.removals")["counts"] == {"removed":2}
