"""Optional local integration. Explicit client paths + deterministic loopback responses only.

This is a transport and state-machine test, not a model quality assessment.
Never reads an existing session directory or uses real provider credentials.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import contextmanager
from pathlib import Path
import sys
import threading
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge import edone_bridge as bridge, edone_native as native, edone_visible as visible
from bridge.edone_collab import Desk
from demo.collaboration import sandbox, seed

dump = bridge.compact
MEASURED_SAMPLE = dict(window_tokens=64000, used_tokens=5000, reserve_tokens=2048)
REQUEST = "初稿按发货判断 MX-02。应收 100，凭证显示已签 60。"
REPLY = "初稿按发货日计算。"
UPDATE = "改为足量签收才算完成。部分签收列为待核。"
ACK = "确认按签收凭证逐笔复核。"


def contains(obj, term):
    if isinstance(obj, str):
        return term in obj
    if isinstance(obj, list):
        return any(contains(i, term) for i in obj)
    return isinstance(obj, dict) and any(contains(obj.get(k), term) for k in ("content", "text"))


class Fixture(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, body, content_type="application/json", code=200):
        payload = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path.split("?")[0].endswith("/models"):
            values = [dict(id=k, object="model") for k in ("deepseek-v4-flash","deepseek-v4-pro")]
            self.reply(dump(dict(object="list", data=values)))
        else:
            self.reply("{}", code=404)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        endpoint = self.path.partition("?")[0].rsplit("/", 1)[-1]
        if not 0<size<4_000_000 or endpoint not in ("messages","responses"):
            self.reply("{}", code=400)
            return
        payload = json.loads(self.rfile.read(size))
        prompts = payload.get("input",payload.get("messages", []))
        if not self.server.answers:
            self.reply("{}", code=400)
            return
        expected, answer = self.server.answers.pop(0)
        ok = all(contains(prompts,s) for s in expected)
        self.server.results.append((endpoint,ok))
        if not ok:
            self.reply("{}", code=400)
            return
        mid, model = "msg_"+uuid4().hex, payload.get("model")
        if endpoint=="messages":
            base = dict(type="message", id=mid, model=model, role="assistant", content=[], stop_reason=None,
                        stop_sequence=None, usage=dict(input_tokens=2000,output_tokens=1,
                        cache_creation_input_tokens=0,cache_read_input_tokens=0))
            if not payload.get("stream"):
                self.reply(dump({**base,"content":[dict(type="text",text=answer)],"stop_reason":"end_turn"}))
                return
            stream = [
                dict(type="message_start",message=base),
                dict(type="content_block_start",index=0,content_block=dict(type="text",text="")),
                dict(type="content_block_delta",index=0,delta=dict(type="text_delta",text=answer)),
                dict(type="content_block_stop",index=0),
                dict(type="message_delta",delta=dict(stop_reason="end_turn",stop_sequence=None),usage=dict(output_tokens=200)),
                dict(type="message_stop")]
        else:
            base = dict(id="resp_"+uuid4().hex,object="response",created_at=int(time.time()),
                        status="in_progress",model=model,output=[])
            entry = dict(id=mid,type="message",role="assistant",status="in_progress",content=[],phase="final_answer")
            part = dict(type="output_text",text=answer,annotations=[])
            done = {**entry,"status":"completed","content":[part]}
            complete = {**base,"output":[done],"status":"completed",
                        "usage":dict(input_tokens=2000,output_tokens=200,total_tokens=2200)}
            where = dict(output_index=0,item_id=mid,content_index=0)
            if not payload.get("stream"):
                self.reply(dump(complete))
                return
            stream = [
                dict(type="response.created",response=base),
                dict(type="response.output_item.added",output_index=0,item=entry),
                dict(type="response.content_part.added",**where,part={**part,"text":""}),
                dict(type="response.output_text.delta",**where,delta=answer),
                dict(type="response.output_text.done",**where,text=answer),
                dict(type="response.content_part.done",**where,part=part),
                dict(type="response.output_item.done",output_index=0,item=done),
                dict(type="response.completed",response=complete)]
        self.reply("".join("event: "+v["type"]+"\ndata: "+dump({**v,"sequence_number":i})+"\n\n"
                           for i, v in enumerate(stream)), "text/event-stream")


@contextmanager
def provider(*answers,handler=None):
    with ThreadingHTTPServer(("127.0.0.1",0),handler or Fixture) as server:
        server.answers = list(answers)
        server.results = []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:"+str(server.server_port)
            assert not server.answers and len(answers)==len(server.results) and all(v[1] for v in server.results)
        finally:
            server.shutdown()
            thread.join()


class Client(bridge.Client):
    def __init__(self, person):
        from fastapi.testclient import TestClient
        from server import app, auth, access
        super().__init__()
        token = access.issue(person,"offline",["context.pending","context.receipt","collab.get","collab.capabilities","collab.packet","collab.claim",
                        "collab.signal","collab.submit","project.get","session.get","session.register",
                        "kb.read","material.download"],1)
        self.http = TestClient(app.app,base_url="https://"+auth.HOSTS["mcp"])
        self.http.headers.update({"Authorization":"Bearer "+token["token"]})

    def post(self,msg):
        reply = self.http.post("/mcp",json=msg)
        return None if reply.status_code==202 else reply.json()


def check_planned_work(C, people, args, project, refs):
    """One executor owns two deliverables. A separate reviewer returns a plausible but wrong claim."""
    owner, executor, reviewer = people["owner"], people["proposal"], people["reviewer"]
    change = lambda name, **kwargs: C.dispatch(owner,"collab."+name,kwargs)
    inspect = lambda name, **kwargs: C.dispatch(reviewer,"collab."+name,kwargs)
    facts = "样例项目口径。MX-02 共 100，已签 60，缺凭证时须标待核。"
    plan = "计划分两步，先汇总签收量再做差额核对，提交工作稿与验证记录。"
    src = change("capture",title="人工选录计划",host="Antigravity",device="演练设备",
                 source_key=bridge.sha("sample-selected-plan"),confirmed=True,
                 events=[dict(kind="user",text=facts),dict(kind="assistant",text=plan),
                         dict(kind="correction",text=UPDATE)])
    goal = dict(project=project,title="执行与复核",purpose="核对签收，报告差额",source=src["id"],
                version=src["version"],sha=src["sha"],include=[2],knowledge=refs,
                corrections=[dict(by=3,previous=1,resolution="凭证不全不得完成")],
                proposal=dict(actor=executor.uid,host="DSH",deliverable="工作稿"),
                demo=dict(actor=executor.uid,host="manual",deliverable="验证记录"),
                reviewer=reviewer.uid,expires=C.now()+3600,progress=100,review_export=True,
                required_terms=["MX-02","待核"])
    proof = change("preview",goal=goal)["proof"]
    job = change("confirm",goal=goal,proof=proof,confirmed=True)
    key = dict(id=job["id"],revision=job["revision"])
    client = Client(executor)
    desk = Desk(client)
    offer = desk.plan(job["id"],"proposal","专用设备",window=MEASURED_SAMPLE)
    desk.load(offer["ticket"])
    desk.claim(offer["projection"])
    initial = "MX-02 签收记录未齐，待核。"
    followup = C.ROOT.parent/"request-detail.txt"
    followup.write_text("补上可复算的差额。",encoding="utf-8")
    finished = "MX-02 应收 100，已签 60，差额 40，待核。"
    with provider(([facts,plan,UPDATE,"凭证不全不得完成"],initial),
                  ([facts,plan,UPDATE,initial,"补上可复算的差额。"],finished)) as address:
        engine = native.Native("DSH",desk.home/"native",binary=args.dsh,node=args.node,fixture=address,timeout=70)
        draft = desk.draft(offer["projection"],allow_model=True,engine=engine)
        desk = Desk(client).load(offer["ticket"])
        engine = native.Native("DSH",desk.home/"native",binary=args.dsh,node=args.node,fixture=address,timeout=70)
        meter = desk.meter(MEASURED_SAMPLE)["meter"]
        approval = desk.continuation(followup,meter)[1]["confirmation"]
        final = desk.draft(approval,allow_model=True,engine=engine,followup=followup,meter=meter)
        assert desk.inspect()[0] == finished and draft["native_sha"] == final["native_sha"]
        assert desk.reconcile()["server_turn"] == 2
        desk.submit(final["content_sha"],"重新核算 100-60=40")
    second = Desk(client)
    delivery = second.plan(job["id"],"demo","手工设备")
    second.load(delivery["ticket"])
    second.claim(delivery["projection"])
    sample = C.ROOT.parent/"manual-check.md"
    # The two literal terms are present but the conclusion is demonstrably wrong.
    mistake = "MX-02 已全部完成，从待核清单移除。"
    sample.write_text(mistake,encoding="utf-8")
    second.submit(second.inspect(sample)[1]["content_sha"],"仅做文字检查",filename=sample)
    snapshot = inspect("get",id=job["id"])
    assert snapshot["effective"]=="review" and snapshot["slots"][0]["meta"]["turn"]==2
    bundle = inspect("review_pack",**key,seal=snapshot["seal"],confirmed=True)
    assert bridge.sha(bundle["body"])==bundle["sha"]
    flagged = "验证记录与签收数字冲突，应保留差额 40 件待核。"
    with provider(([facts,plan,UPDATE,finished,mistake,"仅做文字检查","edone.review.v1"],flagged)) as address:
        advice = native.Native("Codex",C.ROOT.parent/"reader",binary=args.codex,node=args.node,
                               fixture=address,timeout=70).launch(bundle["body"])
    assert advice["text"]==flagged and inspect("get",id=job["id"])["state"]=="review"
    inspect("review",**key,seal=snapshot["seal"],passed=False,note="复算差额 40 件。退回第二项错误结论。")
    assert change("get",id=job["id"])["state"]=="returned"
    assert C.dispatch(owner,"project.get",dict(id=project))["progress"]==80
    print("Selected plan, two DSH turns, manual evidence, Codex review text, human-role return and unchanged project: ok")


def exercise(args):
    with sandbox() as (C, people):
        root = C.ROOT.parent
        with provider(([REQUEST],REPLY),([REQUEST,REPLY,UPDATE],ACK)) as url:
            host = native.Native("DSH",root/"origin",binary=args.dsh,node=args.node,fixture=url,timeout=60)
            first = host.launch(REQUEST)
            again = host.launch(UPDATE,resume=first["native"])
            assert first["native"]==again["native"] and again["text"]==ACK
        files = list((root/"origin/dsh").rglob("session.v4.jsonl.zstd"))
        assert len(files)==1 and files[0].resolve().is_relative_to(root.resolve())
        selected = root/"selected.json"
        visible.prepare(files[0],selected,[2])
        record = json.loads(selected.read_bytes())
        assert [r["text"] for r in record["events"]]==[REQUEST, REPLY, UPDATE, ACK]
        assert record["sourceId"]==first["native"] and record["counts"]["correction_count"]==1
        print("DSH new, close, resume, export and exact correction: ok",flush=True)
        ids = seed(C,people)
        owner = people["owner"]
        operate = lambda key,**args: C.dispatch(owner,"collab."+key,args)
        source = operate("capture",title="DSH 样例",host="DSH",device="离线设备",confirmed=True,
                         source_key=bridge.sha(record["sourceId"]),events=record["events"])
        goal = ids["goal"]
        goal.update(source=source["id"],version=1,sha=source["sha"],include=[2,4])
        goal["proposal"]["host"]="Claude Code"
        goal["demo"]["host"]="Codex"
        check = operate("preview",goal=goal)
        task = operate("confirm",goal=goal,proof=check["proof"],confirmed=True)
        key = dict(id=task["id"],revision=1)
        clients = {role:Client(people[role]) for role in ("proposal","demo")}

        def worker(role):
            desk = Desk(clients[role])
            host = goal[role]["host"]
            receipt = desk.plan(task["id"],role,role,window=MEASURED_SAMPLE)
            desk.load(receipt["ticket"])
            desk.claim(receipt["projection"])
            expected = "MX-02 应收 100、已收 60、差额 40，待核。"+goal[role]["deliverable"]
            prompt = native.PREFIX + desk.original()
            assert all(v in prompt for v in (REQUEST,UPDATE,"明细行","正差额"))
            with provider(([prompt],expected)) as url:
                engine = native.Native(host,desk.home/"native",binary=args.claude if role=="proposal" else args.codex,
                                       node=args.node,fixture=url,timeout=70)
                draft = desk.draft(receipt["projection"],allow_model=True,engine=engine)
                assert desk.inspect()[0]==expected
            return desk,draft

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            pending = {role:pool.submit(worker,role) for role in clients}
            for role in ("demo","proposal"):
                desk, draft = pending[role].result()
                desk.submit(draft["content_sha"],"对照样例签收数量与差额")
                print("submitted",role,draft["content_sha"][:12],flush=True)
        inspected = C.dispatch(people["reviewer"],"collab.get",{"id":key["id"]})
        assert inspected["state"]=="review"
        for row in inspected["slots"]:
            assert row["actor"]==people[row["slot"]].uid and row["content"].endswith(row["deliverable"])
            assert "MX-02" in row["content"] and "40，待核" in row["content"]
        C.dispatch(people["reviewer"],"collab.review",dict(**key,seal=inspected["seal"],passed=True,
                    checked_facts=True,checked_outputs=True,note="测试条件匹配"))
        preview = operate("acceptance",**key)
        decision = operate("decide",**key,captured=preview["preview"]["captured"],proof=preview["proof"],
                           confirmed=True,approve=True,note="固定回复样例")
        op = dict(**key,action=decision["action"],proof=preview["proof"],confirmed=True)
        result = operate("execute",**op)
        assert result==operate("execute",**op) and result["state"]=="archived"
        assert C.dispatch(owner,"project.get",dict(id=ids["project"]))["progress"]==80
        print("Two native clients, two sources, reverse return, role checks, single local write: ok")
        check_planned_work(C,people,args,ids["project"],goal["knowledge"])
        print("Synthetic loopback replies and simulated capacity. No live model evaluation.")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for engine in ("dsh","claude","codex"):
        p.add_argument("--"+engine,required=True)
    p.add_argument("--node")
    exercise(p.parse_args())
