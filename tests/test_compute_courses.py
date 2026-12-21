"""Use a real, temporary YSCOT process and the ASGI application on loopback."""
from concurrent.futures import ThreadPoolExecutor
import hmac
import json
import os
import secrets
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from conftest import call
from server import core as C
from server.app import app
from test_access import browser
from test_compute import ENTRY, MODEL, grant, mock_gateway, provision, set_policy
from test_courses import launch_course, who


@pytest.fixture
def compute_server(users, monkeypatch):
    monkeypatch.setenv("EDONE_COMPUTE_COURSES","1")
    # Reserve the port until Uvicorn takes over. No reliance on a public listener.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        service=uvicorn.Server(uvicorn.Config(app,log_level="warning",access_log=False,
                                             lifespan="off",proxy_headers=False,ws="none"))
        thread=threading.Thread(target=service.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(150):
                if service.started:break
                time.sleep(0.02)
            assert service.started
            yield port
        finally:
            service.should_exit=True
            thread.join(6)
            assert not thread.is_alive()


@pytest.fixture
def managed_course(compute_server,tmp_path,monkeypatch):
    yield from launch_course(tmp_path,monkeypatch,compute_server)


def test_course_signature_and_replay(users,compute_server,monkeypatch,mock_gateway):
    secret=secrets.token_hex(36)
    monkeypatch.setenv("EDONE_YSCOT_SECRET",secret)
    admin,teacher,_=users
    provision(admin,teacher)
    body=C.dump(dict(uid=teacher.uid,room="A123",body={
        "model":"untrusted","messages":[dict(role="user",content="demo")]})).encode()
    stamp=str(C.now())+"."+secrets.token_hex(16)
    signed=("course-compute-v1."+stamp+".").encode()+body
    signature=stamp+"."+hmac.digest(secret.encode(),signed,"sha256").hex()
    headers={"Host":"courses.team.example.test","Content-Type":"application/json","X-EDone-Compute":signature}
    with httpx.Client(base_url=f"http://127.0.0.1:{compute_server}",trust_env=False) as client:
        def send(b=body):
            return client.post("/__compute/course",headers=headers,content=b)
        assert send().status_code==404
        headers["X-EDone-Internal"]="course-v1"
        assert send(body+b" ").status_code==401
        assert send().status_code==200
        assert send().status_code==409
        assert len(mock_gateway)==1 and json.loads(mock_gateway[0].content)["model"]==MODEL


def test_course_compute_roles_and_limits(users,managed_course,mock_gateway):
    a,t,s=users
    b,_=provision(a,t)
    grant(b,a)
    room=call(t,"course.room.create",title="试用课堂")["code"]
    http=managed_course
    def model(action,ctx):
        return http.post("/api/admin/model",params={"room":room},headers=who(ctx),json={"action":action})
    assert http.get("/api/me",headers=who(a)).json()["compute"]
    assert model("save",a).status_code==409
    assert model("test",t).status_code==403
    r=model("test",a)
    assert r.status_code==200,r.text
    assert r.json()["reply"]=="83"
    assert len(mock_gateway)==1
    assert json.loads(mock_gateway[0].content)["max_tokens"]==128
    assert C.one(a.db,"SELECT uid,room,app FROM compute_calls")==dict(uid=a.uid,room=room,app="courses")
    set_policy(b,a.db,"courses",day_requests=1)
    r=model("test",a)
    assert r.status_code==429 and "上限" in r.json()["error"],r.text
    assert r.json()["quota"]["period"]=="day_requests"
    assert len(mock_gateway)==1
    assert b.post("/api/compute/admin/model",json={**ENTRY,"revision":1,"max_output":8500}).status_code==200
    r=http.post("/api/generate/course",params={"room":room},headers=who(t),json={"outline":"课堂测试"})
    assert r.status_code==429 and "上限" in r.json()["error"],r.text
    assert r.json()["quota"]["period"]=="day_requests"
    assert len(mock_gateway)==1
    set_policy(b,a.db,"courses",day_requests=0)
    set_policy(b,a.db,"courses",day_fen=1)
    r=http.post("/api/generate/course",params={"room":room},headers=who(t),json={"outline":"课堂测试"})
    assert r.status_code==429 and "课堂运行今日人民币额度不足" in r.json()["error"]
    assert r.json()["quota"]["scope"]=="courses" and "重置" in r.json()["error"]
    assert len(mock_gateway)==1
    set_policy(b,a.db,"courses",day_fen=0)
    a.db.execute("INSERT INTO grants VALUES(?,?,0)",(a.uid,'course.room.list'))
    assert model("test",a).status_code==403
    assert len(mock_gateway)==1


def test_concurrent_teachers(users,managed_course,mock_gateway):
    a,t,s=users
    b,_=provision(a,t)
    grant(b,s)
    # A classroom can request 8500 output tokens. Exercise Flash peak rates
    # under the example 35-fen per-member allowance.
    price=dict(input="2",read="0.04",output="8",write="2",long_write="2")
    assert b.post("/api/compute/admin/model",json={**ENTRY,"revision":1,"max_output":8500,"custom_price":price}).status_code==200
    jobs=[]
    for person in (t,s):
        code=call(person,"course.room.create",title="课堂 "+person.uid)["code"]
        jobs.append((code,person.uid,who(person)))
    def generate(job):
        code,uid,headers=job
        return managed_course.post("/api/admin/quizgen",params={"room":code},headers=headers,
                                   json=dict(source="演示材料 "+uid))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(generate,jobs))
    assert all(r.status_code==200 for r in results),[r.text[:220] for r in results]
    assert len(mock_gateway)==2
    assert {(r["room"],r["uid"]) for r in C.rows(a.db,"SELECT room,uid FROM compute_calls")}=={
        (code,uid) for code,uid,_ in jobs}
    for code,uid,_ in jobs:
        row=C.one(a.db,"SELECT app,state,units,cost_nano FROM compute_calls WHERE uid=? AND room=?",(uid,code))
        assert row==dict(app="courses",state="ok",units=17,cost_nano=64000)


def test_short_answers_use_submitter_and_label_fallback(users,managed_course,mock_gateway):
    admin,teacher,learner=users
    b,_=provision(admin,teacher)
    room=call(teacher,"course.room.create",title="简答题测试")["code"]
    def post(person,path,**data):
        r=managed_course.post("/api/"+path,params={"room":room},headers=who(person),json=data)
        assert r.status_code==200,r.text
        return r.json()
    post(teacher,"admin/quizbank",bank={"short":[{"q":"演示问题","ref":"示例"}]})
    for stage in ("rule-fallback","model"):
        if stage=="model":grant(b,learner)
        post(teacher,"admin/quiz",action="publish",mode="seq",counts={"short":1},scores={"short":10})
        post(learner,"quiz/submit",name="演示",tail="1100",answers={})
        detail=post(teacher,"admin/quiz/student",key="演示|1100")["items"][0]
        assert detail["via"]==stage
        if stage=="rule-fallback":assert not mock_gateway
    assert len(mock_gateway)==1
    assert C.one(admin.db,"SELECT uid,room,app FROM compute_calls")==dict(uid=learner.uid,room=room,app="courses")
    assert detail["score"]==8.3
    for text in ("演示无效分数","演示无最终答案"):
        post(teacher,"admin/quizbank",bank={"short":[{"q":text,"ref":"示例"}]})
        post(teacher,"admin/quiz",action="publish",mode="seq",counts={"short":1},scores={"short":10})
        post(learner,"quiz/submit",name="演示",tail="1100",answers={})
        detail=post(teacher,"admin/quiz/student",key="演示|1100")["items"][0]
        assert detail["via"]=="rule-fallback"
    assert len(mock_gateway)==3
    set_policy(b,admin.db,learner.uid,day_requests=3)
    post(teacher,"admin/quizbank",bank={"short":[{"q":"第四题","ref":"要点"}]})
    post(teacher,"admin/quiz",action="publish",mode="seq",counts={"short":1},scores={"short":10})
    result=post(learner,"quiz/submit",name="演示",tail="1100",answers={})
    assert "个人今日请求已达上限" in result["computeNotice"] and "按规则评分" in result["computeNotice"]
    review=post(teacher,"admin/quiz/student",key="演示|1100")
    assert review["items"][0]["reason"]=="quota" and "重置" not in str(review)
    assert len(mock_gateway)==3
