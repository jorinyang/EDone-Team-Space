"""Revoke synthetic EDone jobs while a local provider is holding a native request.

No model inference, no workspace or production login. The program checks
termination of the local client connection, never a remote provider's storage.
"""
from __future__ import annotations

import argparse
import concurrent.futures
from copy import deepcopy
import sys
from pathlib import Path
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_collaboration import (Client, Desk, Fixture, MEASURED_SAMPLE, bridge,
                                  native, provider, sandbox, seed)


def run(C, people, plan, host, binary, node, late=False):
    goal = deepcopy(plan)
    goal["proposal"]["host"] = host
    def owner(name, **args):
        return C.dispatch(people["owner"],"collab."+name,args)

    proof = owner("preview",goal=goal)["proof"]
    task = owner("confirm",goal=goal,proof=proof,confirmed=True)
    client = Client(people["proposal"])
    desk = Desk(client)
    offer = desk.plan(task["id"],"proposal","演练终端",window=MEASURED_SAMPLE)
    assert offer["managed"]
    desk.load(offer["ticket"])
    desk.claim(offer["projection"])
    lease = desk.lease()
    waiting, release, disconnected = (threading.Event() for _ in range(3))
    answer = "MX-02 仍待核，固定测试响应。"

    class Holding(Fixture):
        def reply(self, body, content_type="application/json", code=200):
            if self.command!="POST" or code!=200:
                return super().reply(body,content_type,code)
            waiting.set()
            if late:
                assert release.wait(35)
                return super().reply(body,content_type,code)
            # Wait for the client to close the request without a provider response.
            self.connection.settimeout(22)
            try:
                if self.connection.recv(1)==b"":
                    disconnected.set()
            except ConnectionError:
                disconnected.set()
            finally:
                self.close_connection = True

    class Running(native.Native):
        def launch(self, message, *, resume=None):
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(super().launch,message,resume=resume)
                try:
                    assert waiting.wait(35) and not future.done()
                    owner("revoke",id=task["id"],revision=task["revision"],reason="本地测试撤回")
                    assert owner("get",id=task["id"])["effective"]=="revoked"
                    if not late:
                        err = future.exception(timeout=18)
                        assert isinstance(err,bridge.BridgeError) and "REMOVE_CONTEXT" in str(err), err
                        assert disconnected.wait(2), "Native provider connection is still active"
                finally:
                    release.set()
                return future.result(timeout=45)

    def refused(fn):
        try:
            fn()
        except bridge.BridgeError as e:
            assert any(word in str(e) for word in ("REMOVE_CONTEXT","失效","撤回","不可见","权限")), str(e)
            return
        raise AssertionError("Stale client or result remained usable")

    try:
        with provider((["MX-02"],answer),handler=Holding) as url:
            engine=Running(host,desk.home/"native",binary=binary,node=node,fixture=url,timeout=55)
            if late:
                # Deliberately let a late response finish to exercise post-return checks.
                engine.guard_interval=60
            refused(lambda:desk.draft(offer["projection"],allow_model=True,engine=engine))
        state=desk.state
        assert state["phase"]=="removed" and "native" not in state and "handle" not in state
        assert not (desk.home/"packet.json").exists() and not list(desk.home.glob("*.txt"))
        assert "REMOVE_CONTEXT" in (desk.home/"REMOVAL.md").read_text(encoding="utf-8")
        refused(lambda:desk.submit(bridge.sha(answer),"固定回包"))
        old=dict(slot="proposal",target=state["run"]["target"],basis=state["basis"],
              projection=state["receipt"]["projection"],pins=state["receipt"]["pins"],
              native=bridge.sha("stale-run"),format="markdown",content=answer,
              confirmed=True,validation="本地样例")
        refused(lambda:client.call("collab.submit",lease=lease,result=old))
        ledger=C.dispatch(people["owner"],"context.removals",dict(ref=task["id"]))
        assert ledger["counts"]=={"removed":1} and ledger["items"][0]["residual"]=="external_history"
        print(host,engine.version,"late result isolated" if late else "connection stopped",
              "removal confirmed, stale submission denied",flush=True)
    finally:
        client.http.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("dsh","claude","codex","node"):
        parser.add_argument("--"+name)
    args=parser.parse_args()
    if not any((args.dsh,args.claude,args.codex)):
        parser.error("Specify at least one native client path.")
    with sandbox() as (C,people):
        goal=seed(C,people)["goal"]
        for host,binary in (("DSH",args.dsh),("Codex",args.codex),("Claude Code",args.claude)):
            if binary:
                run(C,people,goal,host,binary,args.node)
                run(C,people,goal,host,binary,args.node,late=True)


if __name__=="__main__":
    main()
