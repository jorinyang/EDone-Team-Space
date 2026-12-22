"""Shared, per-member station inference. All inputs, logins and providers are synthetic."""
import json
import sqlite3
import uuid
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from conftest import call
from test_access import browser, client
from test_compute import mock_gateway, set_policy, provision, grant, issue, MODEL, BODY, CHANNEL
from server import core as C, auth, compute_budget as B, compute_features as F

BASE = "/api/compute/features/"


@pytest.fixture(autouse=True)
def separate_tenants(monkeypatch):
    # Each test has its own DB but reuses the same synthetic ids.
    monkeypatch.setattr(auth,"rate",auth.Limiter())


def action(**extra):
    return dict(model=MODEL, text="明确下一步\n只处理审核后的段落。", nonce=str(uuid.uuid4())) | extra


def test_station_contract(users, mock_gateway):
    admin, member, newcomer = users
    b, work = provision(admin, member)
    db = member.db
    set_policy(b,db,member.uid,apps=["center","courses"])
    rule = B.policy(db,newcomer.uid)
    assert not rule["enabled"]
    assert [rule[p+"_fen"] for p,_ in B.PERIODS] == [35,123,280]
    assert browser(newcomer,"kb").get(BASE+"clean").status_code == 403
    assert work.post("/api/compute/keys",json=dict(label="个人",models=[MODEL],days=1)).status_code==403
    kb = browser(member,"kb")
    path = BASE+"clean"
    options = kb.get(path)
    assert options.status_code == 200 and CHANNEL not in options.text and "channel" not in options.text
    assert [m["id"] for m in options.json()["models"]] == [MODEL]
    data = action(text='只处理指定文字。\n"片段" 😀')
    size = len(C.dump(data["text"]).encode())-2
    estimate = kb.post(path+"/quote",json=dict(model=MODEL,size=size))
    assert estimate.status_code == 200
    assert not mock_gateway and not C.scalar(db,"SELECT count(*) FROM compute_calls")
    res = kb.post(path,json=data)
    assert res.status_code == 200, res.text
    assert res.json() == dict(text="83",truncated=False,charge=dict(cost_nano=1_700_000,estimated=0,state="ok"))
    assert kb.post(path,json=data).status_code == 409
    assert len(mock_gateway) == 1
    sent = json.loads(mock_gateway[0].content)
    assert sent["messages"][1] == {"role":"user","content":data["text"]}
    assert sent["messages"][0]["role"] == "system" and sent["thinking"] == dict(type="disabled")
    assert sent.keys() == {"messages","model","thinking","max_tokens"}
    row = C.one(db,"SELECT * FROM compute_calls")
    assert row["uid"]==member.uid and row["app"]=="center" and not row["key_id"]
    assert row["reserved_nano"]==estimate.json()["reserved_nano"]
    assert "只处理指定文字" not in str(row) and str(data["nonce"]) not in str(row)
    for scope in (member.uid,"team","center"):
        total = B.totals(db,scope,C.now())
        assert total["day_nano"]==total["month_nano"]==total["week_nano"]==1_700_000
        assert total["day_requests"] == 1
    assert not B.totals(db,newcomer.uid,C.now())["day_nano"]
    for report in (work.get("/api/compute").json()["report"],b.get("/api/compute/admin").json()["report"]):
        assert report["recent"][0]["feature"] == F.FEATURES["clean"].name
        assert report["features"][0]["nano"]==report["apps"][0]["nano"]==report["used"]["day_nano"]
        assert "只处理指定文字" not in str(report)


def test_station_authority_and_request_shape(users,mock_gateway):
    admin,member,_=users
    b,m=provision(admin,member)
    kb=browser(member,"kb")
    path=BASE+"clean"
    assert client("kb").post(path,json=action()).status_code==401
    assert m.post(path,json=action()).status_code==404
    assert browser(member,"courses").get(BASE+"assist").status_code==404
    assert kb.get(BASE+"arbitrary").status_code==404
    for header in ({"Origin":"https://"+auth.HOSTS["context"]},{"X-Edone-Csrf":"wrong"}):
        assert kb.post(path,json=action(),headers=header).status_code==403
        assert kb.post(path+"/quote",json=dict(size=3,model=MODEL),headers=header).status_code==403
    for key in ("uid","app","endpoint","url","channel","key","messages","instructions","system","token","stream"):
        assert kb.post(path,json=action(**{key:"forged"})).status_code==422
    for data in (action(text="  "),action(text="x"*16001),action(nonce="same"),
                 action(text="https://example.invalid/?access_token=abcdefghi"),action(source=dict(id="doc"))):
        assert kb.post(path,json=data).status_code==422
    assert kb.post(path,json=action(model="not-enabled")).status_code==403
    assert kb.post(path+"/quote",json=action()).status_code==422
    assert kb.get(path).status_code==200
    db=admin.db
    db.execute("INSERT INTO grants VALUES(?,?,0)",(member.uid,"material.upload"))
    assert kb.post(path,json=action()).status_code==403
    db.execute("DELETE FROM grants WHERE uid=?",(member.uid,))
    set_policy(b,db,member.uid,apps=["courses"])
    assert kb.post(path,json=action()).status_code==403
    set_policy(b,db,member.uid,apps=["center"])
    db.execute("INSERT INTO grants VALUES(?,?,0)",(member.uid,"compute.use"))
    assert kb.post(path,json=action()).status_code==403
    db.execute("UPDATE users SET active=0 WHERE id=?",(member.uid,))
    assert kb.post(path,json=action()).status_code==401
    assert not mock_gateway and not C.scalar(db,"SELECT count(*) FROM compute_calls")


def test_revoked_source_and_actor(users,mock_gateway,tmp_path):
    admin,member,other=users
    b,_=provision(admin,member)
    grant(b,other)
    personal=browser(member,"context")
    teammate=browser(other,"context")
    path=BASE+"context"
    rec=call(member,"session.register",title="用户报告",body="完整内容，从未选择隐私部分")
    source=dict(id=rec["id"],version=1,scope="team")
    assert teammate.post(path,json=action(source=source)).status_code==404
    assert personal.post(path,json=action(source=source)).status_code==404
    call(member,"session.publish",id=rec["id"],version=1,confirm_team=True)
    assert teammate.post(path,json=action(source=source)).status_code==200
    assert C.scalar(admin.db,"SELECT uid FROM compute_calls")==other.uid
    assert "从未选择隐私部分" not in mock_gateway[0].content.decode()
    assert source["id"] not in mock_gateway[0].content.decode()
    call(member,"session.unpublish",id=source["id"])
    assert teammate.post(path,json=action(source=source)).status_code==404
    assert personal.post(path,json=action(source=source)).status_code==404
    assert personal.post(path,json=action(source=dict(id=source["id"],version=1))).status_code==200
    p=call(other,"project.create",title="示例计划")
    projects=browser(member,"project")
    assert projects.post(BASE+"project",json=action(source=dict(id=p["id"],version=1))).status_code==200
    assert projects.post(BASE+"project",json=action(source=dict(id=p["id"],version=2))).status_code==409
    (tmp_path/"knowledge").mkdir(exist_ok=True)
    with sqlite3.connect(tmp_path/"knowledge/catalog.sqlite") as catalog:
        catalog.executescript("CREATE TABLE docs(id TEXT,restricted INTEGER);INSERT INTO docs VALUES ('open',0),('hidden',1);")
    catalog.close()
    kb=browser(member,"kb")
    grant(b,admin)
    assert kb.post(BASE+"read",json=action(source=dict(id="hidden"))).status_code==404
    assert browser(admin,"kb").post(BASE+"read",json=action(source=dict(id="hidden"))).status_code==403
    assert kb.post(BASE+"read",json=action(source=dict(id="open"))).status_code==200
    assert len(mock_gateway)==4


@pytest.mark.parametrize("scope",["personal","center","team"])
@pytest.mark.parametrize("period",["day","week","month"])
def test_cross_entry_quota_and_beijing_reset(users,mock_gateway,scope,period,monkeypatch):
    admin,member,other=users
    b,m=provision(admin,member)
    db=member.db
    now=C.now()
    monkeypatch.setattr(B,"now",lambda:now)
    # Use a real settled call. Adjust its synthetic price to exactly ¥0.01.
    assert m.post("/api/compute/play",json=dict(model=MODEL,text="trial")).status_code==200
    db.execute("UPDATE compute_calls SET cost_nano=10000000 WHERE uid=?",(member.uid,))
    target=member.uid if scope=="personal" else scope
    set_policy(b,db,target,**{period+"_fen":1})
    kb=browser(member,"kb")
    for res in (kb.post(BASE+"clean/quote",json=dict(model=MODEL,size=4)),
                kb.post(BASE+"clean",json=action()),m.post("/api/compute/play",json={"text":"trial","model":MODEL})):
        assert res.status_code==429,res.text
        q=res.json()["quota"]
        assert q["scope"]==scope and q["period"]==period and q["remaining_nano"]==0
        assert q["reset_at"]==B.next_reset(period, now) > now
        assert "北京时间" in res.text and "不扣额度" in res.text and "重置" in res.text
    if scope!="center":
        _,h=issue(m)
        response=client("api").post("/v1/chat/completions",headers=h,json=BODY)
        assert response.status_code==429 and response.json()["error"]["quota"]["scope"]==scope
    assert len(mock_gateway)==1 and C.scalar(db,"SELECT count(*) FROM compute_calls")==1


def test_beijing_calendar_on_year_end_and_leap_day():
    def second(date):
        return int(datetime.fromisoformat(date).replace(tzinfo=B.SHANGHAI).timestamp())
    year_end=second("2026-12-31T23:59:59")
    assert B.next_reset("day",year_end)==B.next_reset("month",year_end)==year_end+1
    assert B.next_reset("week",year_end)==second("2027-01-04")
    assert B.next_reset("month",second("2028-02-28"))==second("2028-03-01")


def test_two_features_race_one_remaining_slot(users,mock_gateway):
    admin,member,other=users
    b,_=provision(admin,member)
    grant(b,other)
    set_policy(b,admin.db,"team",day_requests=1)
    kb=browser(member,"kb")
    timeline=browser(other,"context")
    def start(pair):
        ctx,task=pair
        return ctx.post(BASE+task,json=action())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(start,[(kb,"clean"),(timeline,"organize")]))
    assert sorted(r.status_code for r in results)==[200,429]
    assert len(mock_gateway)==1
    assert C.scalar(admin.db,"SELECT count(*) FROM compute_calls")==1


def test_all_station_features_registered_and_no_direct_provider_in_pages():
    pages=Path(__file__).resolve().parents[1]/"web"/"src"
    html="\n".join(p.read_text(encoding="utf8") for p in pages.glob("*.tsx"))
    for slug,item in F.FEATURES.items():
        assert f'feature="{slug}"' in html
        assert set(item.permissions)<=C.TOOLS.keys()
        assert set(item.sites)<=auth.HOSTS.keys()
    # New product pages must not ship credentials or post directly to a provider.
    for p in pages.glob("*.tsx"):
        src=p.read_text(encoding="utf8")
        assert "EDONE_SUB2API_CONFIG=" not in src
        if not p.name.startswith("Compute"):
            assert "/v1/chat/completions" not in src


def test_restricted_skill_is_not_forwarded_even_for_admin(users,mock_gateway,monkeypatch):
    admin,member,_=users
    manager,_=provision(admin,member)
    grant(manager,admin)
    client=browser(admin,"ability")
    source=dict(id="sample_skill")
    row={"restricted":True}
    monkeypatch.setattr(F.abilities,"skill_row",lambda c,id:row)
    assert client.post(BASE+"skill",json=action(source=source)).status_code==403
    assert not mock_gateway and not C.scalar(admin.db,"SELECT count(*) FROM compute_calls")
    row["restricted"]=False
    assert client.post(BASE+"skill",json=action(source=source)).status_code==200
    assert len(mock_gateway)==1
    assert source["id"] not in mock_gateway[0].content.decode()
