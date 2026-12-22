"""Sliding windows are additional protection on the same calls, with no member debit."""
from datetime import datetime
import time

import pytest

from server import compute_guard as G, compute_budget as B, core as C, auth
from test_compute import mock_gateway, provision, MODEL
from test_access import browser
from test_compute_features import BASE, action

USD=10**9
RATE=dict(input="0.2",output="0.8",read="0.003",write="0.2",long_write="0.2")
START=int(datetime(2026,12,31,23,59,59,tzinfo=B.SHANGHAI).timestamp())


@pytest.fixture(autouse=True)
def rate(monkeypatch):
    monkeypatch.setattr(auth,"rate",auth.Limiter())


def protect(db,t,prior=0,recent=None):
    with C.transaction(db):
        rule=G.Guard(channel="private",day=10*USD,week=50*USD,lifetime=200*USD,
                     prices={MODEL:RATE},brought_forward=prior,recent=recent or [])
        G.initialize(db,rule,t)
        return rule


@pytest.mark.parametrize("admin_view", [False, True])
def test_reporting_uses_one_clock_at_year_end(users, mock_gateway, monkeypatch, admin_view):
    admin, member, _ = users
    manager, personal = provision(admin, member)
    # The next clock read would be a different day, month and year in Shanghai.
    ticks = iter((START, START + 1))
    monkeypatch.setattr(B, "now", lambda: next(ticks))
    response = manager.get("/api/compute/admin") if admin_view else personal.get("/api/compute")
    assert response.status_code == 200
    report = response.json()["report"]
    assert report["week"][-1]["date"] == B.windows(START)[0]
    assert next(ticks, None) == START + 1


def test_real_window_and_consistent_settlement(users,mock_gateway,monkeypatch):
    admin,member,_=users
    b,m=provision(admin,member)
    db=admin.db
    protect(db,START,160*USD,[(START-8,570)])
    monkeypatch.setattr(B,"now",lambda:START)
    result=browser(member,"context").post(BASE+"organize",json=action())
    assert result.status_code==200,result.text
    assert "protection" not in m.get("/api/compute").json()
    assert "gateway" not in m.get("/api/compute").text
    assert m.get("/api/compute/admin").status_code==403
    assert result.json()["charge"]["cost_nano"]==1_700_000
    total=12*200+5*800
    assert C.scalar(db,"SELECT gateway_nano FROM compute_calls")==total
    assert C.scalar(db,"SELECT count(*) FROM compute_calls")==1
    def used(at):
        return [w["used_nano"] for w in G.summary(db,at)[0]["windows"]]
    assert used(START+1)==[570+total,570+total,160*USD+total]
    assert used(START+86399)==[total,570+total,160*USD+total]
    assert used(START+86400)==[0,570+total,160*USD+total]
    assert used(START+7*86400)==[0,0,160*USD+total]
    assert b.get("/api/compute/admin").json()["protection"][0]["windows"][2]["review"]
    assert len(mock_gateway)==1


@pytest.mark.parametrize("span,ago,cost",[("24h",3,10),("7d",90000,50),("lifetime",700000,200)])
def test_protect_at_midnight(users,mock_gateway,monkeypatch,span,ago,cost):
    admin,member,_=users
    _,m=provision(admin,member)
    protect(admin.db,START,cost*USD,[(START-ago,cost*USD)])
    monkeypatch.setattr(B,"now",lambda:START+1)
    res=m.post(BASE+"assist",json=action())
    assert res.status_code==429
    assert res.json()["quota"]==dict(scope="gateway",period=span,reset_at=None)
    assert "私有网关" in res.text and "美元" not in res.text and "不扣额度" in res.text
    assert not mock_gateway and not C.scalar(admin.db,"SELECT count(*) FROM compute_calls")
    monkeypatch.setattr(B,"now",lambda:START+7*86400)
    res=m.post(BASE+"assist",json=action())
    assert res.status_code==(429 if span=="lifetime" else 200)


def test_guard_reserve_fail_interruption_and_cache_rounding(users,mock_gateway):
    admin,member,_=users
    provision(admin,member)
    db=admin.db
    protect(db,C.now())
    def submit():
        return B.reserve(member,"center",MODEL,300,10,16)[0]
    def cost(rid):
        return C.scalar(db,"SELECT gateway_nano FROM compute_calls WHERE id=?",(rid,))
    first=submit()
    assert cost(first)==68000
    B.finish(first,time.monotonic(),"failed",429)
    assert cost(first)==0
    second=submit()
    B.finish(second,time.monotonic(),"interrupted",502)
    assert cost(second)==68000
    third=submit()
    B.finish(third,time.monotonic(),"ok",200,(292,13,256,0,0))
    assert cost(third)==18370
    B.finish(third,time.monotonic(),"failed",500)
    assert cost(third)==18370
    with pytest.raises(C.Problem):
        protect(db,C.now())


def test_guard_installer_and_new_models_fail_closed(users,mock_gateway):
    from deployment.compute_protection import install
    from test_compute import ENTRY
    admin,member,_=users
    b,_=provision(admin,member)
    rule=G.Guard(channel="private",day=10*USD,week=50*USD,lifetime=200*USD,
                 prices={MODEL:RATE})
    with pytest.raises(C.Problem):
        install(admin.db,rule.model_copy(update={"prices":{"another":rule.prices[MODEL]}}))
    assert install(admin.db,rule)[0]["channel"]=="private"
    with pytest.raises(C.Problem):
        install(admin.db,rule)
    data=ENTRY|dict(id="another")
    response=b.post("/api/compute/admin/model",json=data)
    assert response.status_code==503 and "保护单价" in response.text
    assert b.post("/api/compute/admin/model",json=data|dict(enabled=False)).status_code==200
    assert not mock_gateway
