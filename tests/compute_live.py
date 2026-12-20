"""Opt-in integration check for an isolated, loopback Sub2API with a synthetic upstream.

Run with pytest explicitly. Never point the fixture at a vendor account. The private
gateway must have the 'demo' route and reply '83' to the model 'gpt-4o'.
"""
import json
import os
from pathlib import Path

import pytest

from server import core as C
from test_access import browser, client
from test_compute import ENTRY, issue, grant, set_policy
from test_compute_courses import managed_course, compute_server
from test_courses import who
from compute_lab import MODELS

ID="gpt-4o"
MODEL=dict(ENTRY,id=ID,provider="openai",channel="demo",title="演示模型",max_output=8500)


@pytest.fixture
def synthetic(monkeypatch):
    file=os.environ.get("EDONE_COMPUTE_TEST_CONFIG")
    if not file:pytest.skip("isolated gateway not configured")
    path=Path(file).resolve()
    data=json.loads(path.read_text(encoding="utf-8-sig"))
    if (data.get("origin"),set(data.get("channels",{}))) not in [
        ("http://127.0.0.1:19327",{"demo"}),("http://127.0.0.1:19328",set(MODELS))]:
        pytest.fail("loopback synthetic gateway required")
    monkeypatch.setenv("EDONE_SUB2API_CONFIG", str(path))
    return set(data["channels"])


def test_gateway_protocols(users,synthetic):
    admin,member,_=users
    b=browser(admin,"work")
    assert b.post("/api/compute/admin/model",json=MODEL).status_code==200
    set_policy(b,admin.db,"team",enabled=True)
    grant(b,member,[ID])
    home=browser(member,"work")
    api=client("api")
    _,headers=issue(home,[ID])
    assert api.get("/v1/models",headers=headers).json()["data"][0]["id"]==ID
    chat=home.post("/api/compute/play",json={"model":ID,"text":"synthetic test"})
    assert chat.status_code==200 and chat.json()["choices"][0]["message"]["content"]=="83"
    for endpoint in ("chat/completions","responses","messages"):
        for stream in (False,True):
            payload=dict(model=ID,stream=stream)
            if endpoint=="responses":
                payload.update(input="demo",max_output_tokens=128)
            else:
                payload.update(messages=[{"role":"user","content":"demo"}],max_tokens=128)
            response=api.post("/v1/"+endpoint,headers=headers,json=payload)
            assert response.status_code==200,(endpoint,stream,response.status_code)
            assert "83" in response.text
            if stream:assert "event: error" not in response.text
            row=C.one(admin.db,"SELECT state,units,estimated FROM compute_calls ORDER BY rowid DESC")
            print(endpoint,stream,row)
            assert row==dict(state="ok",units=28,estimated=0)
    summary=home.get("/api/compute").json()
    assert summary["report"]["used"]["day_requests"]==7
    assert summary["report"]["used"]["day_tokens"]==196
    assert summary["report"]["used"]["day_nano"]==19_600_000
    assert all(call["cost_nano"]==2_800_000 for call in summary["report"]["recent"])
    assert summary["report"]["used"]["parallel"]==0


def test_course_via_sub2api(users,synthetic,managed_course):
    admin,_,_=users
    b=browser(admin,"work")
    assert b.post("/api/compute/admin/model",json=MODEL).status_code==200
    set_policy(b,admin.db,"team",enabled=True)
    set_policy(b,admin.db,"courses",enabled=True,models=[ID])
    grant(b,admin,[ID])
    response=managed_course.post("/api/admin/model",headers=who(admin),json={"action":"test"})
    assert response.status_code==200 and response.json()["reply"]=="83",response.text
    row=C.one(admin.db,"SELECT uid,app,model,state,units FROM compute_calls")
    assert row==dict(uid=admin.uid,app="courses",model=ID,state="ok",units=28)


def test_gateway_matrix(users,synthetic):
    if len(synthetic)==1:pytest.skip("use the full private protocol lab")
    admin,member,_=users
    web=browser(admin,"work")
    for channel,(platform,model,label) in MODELS.items():
        entry=dict(MODEL,id=model,title=label,channel=channel,
                   provider="aliyun" if channel=="aliyun" else platform)
        assert web.post("/api/compute/admin/model",json=entry).status_code==200
    set_policy(web,admin.db,"team",enabled=True)
    names=[m for _,m,_ in MODELS.values()]
    grant(web,member,names)
    set_policy(web,admin.db,member.uid,rpm=60)
    client_web=browser(member,"work")
    _,headers=issue(client_web,names)
    api=client("api")
    assert {i["id"] for i in api.get("/v1/models",headers=headers).json()["data"]}==set(names)
    problems=[]
    for channel,(platform,model,_) in MODELS.items():
        expected="83" if channel=="demo" else "ok-"+channel
        for stream in (False,True):
            body=dict(model=model,stream=stream,messages=[{"role":"user","content":"demo"}],max_tokens=64)
            r=api.post("/v1/chat/completions",json=body,headers=headers)
            row=C.one(admin.db,"SELECT state,units,estimated FROM compute_calls ORDER BY rowid DESC")
            print(channel,stream,r.status_code,row)
            if (r.status_code!=200 or expected not in r.text or "event: error" in r.text
                    or row!=dict(state="ok",units=28,estimated=0)):
                problems.append((channel,stream,r.status_code,r.text[:100]))
    assert not problems,problems
    assert C.scalar(admin.db,"SELECT COUNT(*) FROM compute_calls WHERE cost_nano=2800000")==16
    body=dict(model=ID,messages=[{"role":"user","content":"demo"}],tools=[
        {"type":"function","function":{"name":"demo_lookup","parameters":{"type":"object",
            "properties":{"demo":{"type":"boolean"}}}}}])
    reply=api.post("/v1/chat/completions",json=body,headers=headers).json()
    assert reply["choices"][0]["message"]["tool_calls"][0]["function"]["name"]=="demo_lookup"
