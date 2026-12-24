"""Run a synthetic, isolated handoff. See docs/handoff-lab.md for boundaries."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import date
import json
from pathlib import Path

from bridge import edone_history as history
from bridge.edone_bridge import BridgeError, Client, literal_file, sync
from . import handoff_evidence as evidence
from .handoff_evidence import Blocked, ROLES, digest, encode, require
from .workspace import workspace

# Fixture telemetry. Never infer the available window of an actual host.
METER = dict(window_tokens=16384, used_tokens=7500)
SCENARIOS = ("preview", "accept", "return", "withdraw", "replace", "detach", "tamper", "interactive")
READ = ["session.get", "kb.read", "kb.list"]
RECEIVER = READ + ["session.list", "session.register", "context.attach", "context.inbox",
                   "context.pull", "context.ack", "context.detach"]
SENDER = READ + ["session.register", "session.update", "session.publish", "session.unpublish"]


class Local(Client):
    """Use the real MCP protocol and tool dispatcher inside TestClient only."""

    def __init__(self, stack, user, scopes):
        from fastapi.testclient import TestClient
        from server import access
        from server.app import app

        super().__init__()
        self.http = TestClient(app, base_url="https://mcp.team.example.test", follow_redirects=False)
        stack.callback(self.http.close)
        grant = access.issue(user, "handoff-lab", scopes, 1)
        self.http.headers["Authorization"] = "Bearer " + grant["token"]

    def post(self, msg):
        response = self.http.post("/mcp", json=msg)
        response.raise_for_status()
        if response.status_code != 202:
            return response.json()


def ref(record):
    return {k: record[k] for k in ("id", "version", "sha")}


def knowledge(client):
    selected = []
    for title in ("订单跟踪中的异常交付预警", "项目验收核对表"):
        item, = client.call("kb.list", q=title)["items"]
        doc = client.call("kb.read", id=item["id"])
        require(doc["next"] is None and doc["parts"], "incomplete fixture")
        part = doc["parts"][0]
        selected.append(dict(id=item["id"], title=title, part=part["part"], content=part["content"]))
    return selected


def reviewed_source(client, replies):
    first, second = evidence.selected_history(replies)
    args = dict(title="订单交付改善", agent="DSH (fixture)", device="Lab")
    initial = client.call("session.register", process=first, **args)
    revised = client.call("session.update", id=initial["id"], version=1, process=second, **args)
    events = first["events"] + second["events"]
    require(revised["sha"] == digest(history.render(events)), "reviewed history changed")
    documents = knowledge(client)
    bundle = client.call("session.register", title="演示案例与方法", kind="material",
                         agent="Lab", device="Lab", body=encode(documents))
    require(bundle["sha"] == digest(encode(documents)), "material changed")
    return evidence.basis(events, ref(revised), documents, ref(bundle)), documents


def review_original(client, expected):
    """Reassemble split events under a separate read-only identity."""
    source = expected["source"]
    events, versions = [], []
    offset = 0
    while True:
        page = client.call("session.get", id=source["id"], version=source["version"],
                           view="events", offset=offset, limit=2000)
        require(ref(page) == source and page["published"] == source["version"], "changed source")
        for item in page["events"]:
            if not item["offset"]:
                events.append(dict(kind=item["kind"], text=""))
                versions.append(item["source_version"])
            require(item["seq"] == len(events) and item["offset"] == len(events[-1]["text"])
                    and item["source_version"] == versions[-1], "event gap")
            events[-1]["text"] += item["text"]
        if page["next"] is None:
            break
        require(offset < page["next"] <= page["length"], "bad cursor")
        offset = page["next"]
    require(digest(history.render(events)) == source["sha"], "incomplete original")
    docs = knowledge(client)
    material = expected["material"]
    require(digest(encode(docs)) == material["sha"]
            and evidence.basis(events, source, docs, material) == expected, "citation changed")
    return [dict(seq=i, version=version, kind=e["kind"], chars=len(e["text"]),
                 text=e["text"] if e["kind"] in evidence.CRITICAL else None)
            for i, (e, version) in enumerate(zip(events, versions), 1)]


def receive(client, role, expected):
    own = client.call("session.register", title=role + " · 交付核对", mode="handoff",
                      agent=role + " (fixture)", device="Lab", body="仅核对样例")
    target = own["id"]
    edges = []
    for key in ("source", "material"):
        obj = expected[key]
        args = dict(source=obj["id"], version=obj["version"], target=target)
        link = client.call("context.attach", **args)
        require(client.call("context.attach", **args)["id"] == link["id"], "duplicate link")
        edges.append(link["id"])

    preflight = client.call("context.pull", id=edges[0])
    require(preflight["state"] == "needs_window" and "body" not in preflight, "unexpected disclosure")
    small = client.call("context.pull", id=edges[0], window=METER, limit=1)
    require(small["state"] == "needs_local_compaction" and "body" not in small, "page bypass")
    try:
        sync(client, target, window=dict(window_tokens=3072, used_tokens=500))
    except BridgeError as error:
        require("未注入、未回执" in str(error), "unexpected preflight error")
        require(not any(e["ack"] for e in client.call("context.inbox", target=target)["active"]),
                "premature ack")
    else:
        raise Blocked("tiny window admitted")

    delivery = sync(client, target, window=METER, ack=False)
    require({v["id"] for v in delivery["references"]} == set(edges), "unexpected edge")
    packet = evidence.projection(literal_file(delivery["file"]), delivery, expected)
    for item in delivery["references"]:
        client.call("context.ack", id=item["id"], sha=item["sha"])
    receipt = dict(role=role, target=target, edges=edges, projection=delivery["sha256"],
                   window=delivery["window"], preflight=[preflight["state"], small["state"], "tiny_blocked"])
    return packet, receipt


def fresh(clients, receipts, expected):
    for client, receipt in zip(clients, receipts, strict=True):
        active = client.call("context.inbox", target=receipt["target"])["active"]
        require({e["id"] for e in active} == set(receipt["edges"]) and all(e["ack"] for e in active),
                "link no longer active")
        require({(e["src"], e["version"], e["sha"]) for e in active} ==
                {(r["id"], r["version"], r["sha"]) for r in (expected["source"], expected["material"])},
                "wrong source")
        require(digest(encode(knowledge(client))) == expected["material"]["sha"], "knowledge changed")


def revoked(client, receipt, source, *, detached=False, replacement=None):
    """Revoking one edge need not revoke access to the published team version."""
    edge = receipt["edges"][0]
    try:
        client.call("context.pull", id=edge, window=METER)
    except BridgeError as error:
        require("不可见" in str(error), "unexpected pull error")
    else:
        raise Blocked("old edge still readable")
    try:
        record = client.call("session.get", id=source["id"], version=source["version"])
    except BridgeError as error:
        require(not detached and "不可见" in str(error), "unexpected source read error")
    else:
        require(detached and ref(record) == source, "unexpected source access")
    new = sync(client, receipt["target"], window=METER)
    require(edge in new["detached"] and evidence.CORRECTION not in literal_file(new["file"])
            and new["active"] == receipt["edges"][1:], "stale projection or unrelated link removed")
    result = dict(target=receipt["target"], detached=edge, old_edge_denied=True,
                  old_read_denied=not detached, old_projection_cleared=True)
    if replacement is not None:
        latest = client.call("session.get", id=source["id"])
        require(latest["published"] == latest["version"] == 3 and ref(latest) == ref(replacement)
                and all(v["src"] != source["id"] for v in new["references"]), "replacement not verified")
        result.update(available_version=latest["version"], auto_attached=False)
    return result


def gate(C, owner, seal):
    """The existing workflow writes only a synthetic project's progress in the temporary DB."""
    from server import loops

    def call(tool, **args):
        return C.dispatch(owner, tool, args)

    project = call("project.create", title="订单交付改善 · 实验", progress=0)
    spec = call("spec.save", name="核对订单成果", objective="确认后登记演示项目进度",
                rules="核对来源与两份成果", allowed=["project.get", "project.progress"])
    flow = call("workflow.save", name="验收演练", spec_id=spec["id"], spec_revision=spec["revision"],
                steps=[dict(tool="project.get", args=dict(id=project["id"])),
                       dict(tool="approve", note="核对两份成果及引用"),
                       dict(tool="project.progress", note="样例成果 " + seal,
                            args=dict(id="$step.1.id", revision="$step.1.revision", status="active",
                                      progress=100, as_of=date.today().isoformat()))])
    run = call("workflow.run", id=flow["id"])["id"]
    loops.tick(owner.db)
    loops.tick(owner.db)
    info = loops.review_info(owner, run)
    require(info["status"] == "waiting" and info["preview"]["operation"]["note"] == "样例成果 " + seal,
            "approval missing")
    require(call("project.get", id=project["id"])["progress"] == 0, "write before approval")
    require(not C.Context(owner.db, owner.user, "mcp").can("workflow.review"), "unsafe approval channel")

    def decide(yes):
        call("workflow.review", id=run, approve=yes, proof=info["preview"]["proof"])
        loops.tick(owner.db)
        after = call("project.get", id=project["id"])
        status = loops.review_info(owner, run)["status"]
        require((status, after["progress"]) == (("done", 100) if yes else ("stopped", 0)), "wrong outcome")
        return status

    return decide, dict(operation="project.progress", before=0, after=100, seal=seal,
                        spec_revision=info["preview"]["spec_rev"], flow_revision=info["preview"]["flow_rev"])


def exercise(scenario="preview", *, replies=evidence.REPLIES, worker=evidence.produce):
    require(scenario in SCENARIOS, "unknown scenario")
    with workspace() as (C, author, reader), ExitStack() as stack:
        from server import auth

        def member(label):
            user = auth.ensure_user(author.db, dict(userid="sample-" + label, name=label + "（演示）"))
            return C.Context(author.db, user)

        sender = Local(stack, author, SENDER)
        clients = [Local(stack, reader, RECEIVER), Local(stack, member("builder"), RECEIVER)]
        verifier = Local(stack, member("reviewer"), READ)
        expected, documents = reviewed_source(sender, replies)
        source = expected["source"]
        require(not clients[0].call("session.list", scope="team")["items"], "shared before selection")
        for obj in (source, expected["material"]):
            sender.call("session.publish", id=obj["id"], version=obj["version"], confirm_team=True)

        receipts, outputs = [], []
        states = ["selected", "shared"]
        report = dict(synthetic=True, scenario=scenario, states=states, evidence=expected, knowledge=documents,
                      receipts=receipts, outputs=outputs, archive=None, workflow="not_started")
        for role, client in zip(ROLES, clients, strict=True):
            packet, receipt = receive(client, role, expected)
            receipts.append(receipt)
            states.extend([role + ":received", role + ":running"])
            outputs.append(evidence.submitted(role, receipt, worker(role, packet)))
            states.append(role + ":submitted")
        fresh(clients, receipts, expected)
        report["events"] = review_original(verifier, expected)
        seal = evidence.verify(outputs, expected)
        report["seal"] = seal
        states.append("verified")
        decide, report["review"] = gate(C, author, seal)
        report["workflow"] = "waiting"
        states.append("waiting")
        if scenario == "preview":
            return report
        if scenario == "interactive":
            print(json.dumps(report, ensure_ascii=False, indent=2))
            decision = input("Synthetic only. Type ACCEPT to approve, otherwise return: ")
            scenario = "accept" if decision == "ACCEPT" else "return"
        updated = None
        if scenario == "withdraw":
            sender.call("session.unpublish", id=source["id"])
        elif scenario == "replace":
            more, _ = history.import_visible([dict(role="user", content="请补充库存信息。"),
                                               dict(role="assistant", content="需要重新核对。")])
            updated = sender.call("session.update", id=source["id"], version=2, title="变更后的任务",
                                  agent="DSH (fixture)", device="Lab", process=more)
            sender.call("session.publish", id=source["id"], version=updated["version"], confirm_team=True)
        elif scenario == "detach":
            clients[0].call("context.detach", id=receipts[0]["edges"][0])
        elif scenario == "tamper":
            outputs[0]["content"]["proposal"].append("未经审阅的新步骤。")

        try:
            fresh(clients, receipts, expected)
            require(evidence.verify(outputs, expected) == seal, "output changed")
        except Blocked as error:
            report["blocked"] = str(error)
            report["workflow"] = decide(False)
            states.append("blocked")
            if scenario in ("withdraw", "replace"):
                report["revocations"] = [revoked(c, r, source, replacement=updated)
                                         for c, r in zip(clients, receipts, strict=True)]
            elif scenario == "detach":
                report["revocations"] = [revoked(clients[0], receipts[0], source, detached=True)]
                fresh(clients[1:], receipts[1:], expected)
            return report

        require(scenario in ("accept", "return"), "negative control failed to block")
        accepted = scenario == "accept"
        report["workflow"] = decide(accepted)
        if accepted:
            states.append("approved")
            fresh(clients, receipts, expected)
            require(evidence.verify(outputs, expected) == seal, "output changed before archive")
            report["archive"] = dict(seal=seal, outputs=[r["submitted_sha"] for r in receipts],
                                     evidence=expected, scope="fictional-example-only")
            states.append("archived")
        else:
            states.append("returned")
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="preview")
    parser.add_argument("--report", type=Path, help="New UTF-8 JSON file for this fixture only")
    args = parser.parse_args()
    result = exercise(args.scenario)
    if args.report:
        with args.report.open("x", encoding="utf-8") as target:
            json.dump(result, target, indent=2, ensure_ascii=False)
    print("Synthetic only | " + " -> ".join(result["states"]))
    for entry in result["receipts"]:
        window = entry["window"]
        print(entry["role"], window["mode"], window["bytes_before"], "->", window["bytes_after"], "bytes")
    print("Workflow:", result["workflow"], "| archive:", bool(result["archive"]))


if __name__ == "__main__":
    main()
