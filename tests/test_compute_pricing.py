"""CNY admission, settlement and tariff changes exercise the production database code."""
from datetime import datetime
import time

import pytest

from server import auth, core as C, compute_budget as B, compute_pricing as P, compute_gateway as G
from test_access import browser
from test_compute import ENTRY, MODEL, grant, mock_gateway, provision, set_policy


@pytest.fixture(autouse=True)
def fresh_rate_windows(monkeypatch):
    # Each test has a new database but reuses the same synthetic user IDs.
    # Keep real rate limits within a test without leaking previous activity.
    monkeypatch.setattr(auth, "rate", auth.Limiter())


def stamp(day, clock):
    return int(datetime.fromisoformat(day+"T"+clock+"+08:00").timestamp())


FLASH = "deepseek-flash"
PEAK = stamp("2026-12-21", "09:00:00")
OFF = stamp("2026-12-20", "09:00:00")


@pytest.mark.parametrize(("clock", "peak"), [
    ("08:59:59", False), ("09:00:00", True), ("11:59:59", True), ("12:00:00", False),
    ("13:59:59", False), ("14:00:00", True), ("17:59:59", True), ("18:00:00", False),
])
def test_peak_boundaries(clock, peak):
    assert P.is_peak(stamp("2026-12-21", clock)) is peak


@pytest.mark.parametrize("day", ["2026-12-19", "2026-12-20", "2026-10-01", "2026-10-06",
                                  "2027-01-01", "2027-02-05", "2027-06-09", "2027-09-15", "2027-10-04"])
def test_holidays_and_weekends(day):
    assert not P.is_peak(stamp(day, "15:30:00"))


def rated(provider, model, t=PEAK, inp=1000, explicit=False):
    book = P.preset(provider, model)
    return P.select(P.freeze(book, t, explicit=explicit), inp)


def test_price_page_matches_the_catalog():
    from handbook import build_pricing

    generated=build_pricing.build()
    assert (build_pricing.ROOT/"docs/compute-pricing.html").read_text(encoding="utf8")==generated
    aliases={name for card in build_pricing.catalog() for name in card["ids"]}
    assert aliases=={model for _,model in P.BOOK}
    assert "connect-src 'none'" in generated
    assert "https://work." not in generated


def test_price_examples_and_fractional_cent():
    inp = P.Usage(10_000, 2_000)
    assert P.charge(rated("deepseek", FLASH), inp) == 36_000_000
    assert P.charge(rated("deepseek", FLASH, OFF), inp) == 18_000_000
    assert P.charge(rated("deepseek", FLASH, OFF), P.Usage(1, 0, 1)) == 20
    assert P.charge(rated("deepseek", FLASH), P.Usage(10000, 2000, 4000)) == 28_160_000
    assert P.charge(rated("deepseek", "deepseek-v4-pro"), inp) == 144_000_000
    assert P.charge(rated("zhipu", "GLM-5.4"), inp) == 136_000_000
    assert P.charge(rated("minimax", "MiniMax-M4"), inp) == 90_000_000
    assert P.charge(rated("kimi", "kimi-k3.1-pro"), P.Usage(1000, 100, 100, 200, 300)) == 22_530_000
    assert P.charge(rated("anthropic", "claude-sonnet-4-6"), P.Usage(100, 50, 20, 30, 10)) == 7_031_241
    assert P.charge(rated("gemini", "gemini-3.5-flash-lite"), P.Usage(1000, 100)) == 3_688_300
    assert P.charge(rated("openai", "gpt-5.4-mini"), P.Usage(1000, 100)) == 8_047_200
    assert P.charge(rated("gemini", "gemini-3.5-flash-lite"), P.Usage(1, 0, 1)) == 202
    with pytest.raises(C.Problem):
        P.charge(rated("deepseek", FLASH), P.Usage(100, 0, 101))


@pytest.mark.parametrize("response", [
    dict(prompt_tokens=393, completion_tokens=11,total_tokens=404,
         prompt_tokens_details=dict(cached_tokens=256), prompt_cache_hit_tokens=256,
         prompt_cache_miss_tokens=137,completion_tokens_details=dict(reasoning_tokens=9)),
    dict(input_tokens=137, output_tokens=11, cache_creation_input_tokens=0,cache_read_input_tokens=256),
    dict(input_tokens=393, output_tokens=11,total_tokens=404,input_tokens_details=dict(cached_tokens=256)),
])
def test_same_cache_charge_across_three_protocols(response):
    gateway=G.Usage()
    gateway.add(dict(usage=response))
    usage=gateway.result()
    assert usage==P.Usage(393,11,256)
    assert P.charge(rated("deepseek",FLASH,OFF),usage)==186120
    assert P.charge(rated("deepseek",FLASH,PEAK),usage)==372240


def test_length_brackets_are_per_request():
    assert rated("aliyun", "qwen3.5-plus", inp=128000)["input"] == "0.8"
    assert rated("aliyun", "qwen3.5-plus", inp=128001)["input"] == "2"
    assert rated("aliyun", "qwen3.5-plus", inp=256000)["read"] == "0.4"
    assert rated("aliyun", "qwen3.5-plus", inp=256001)["input"] == "4"
    assert rated("aliyun", "qwen3.5-plus", inp=256001, explicit=True)["read"] == "0.4"
    assert rated("aliyun", "qwen3.5-plus", inp=256001)["read"] == "0.8"
    assert rated("openai", "gpt-6.2-sol", inp=272000)["input"] == "13.412"
    assert rated("openai", "gpt-6.2-sol", inp=272001)["input"] == "26.824"


def test_capacity_exact_inversion_across_catalog():
    assert len({p for p, _ in P.BOOK}) == 8
    for book in P.BOOK.values():
        for rate in book["rates"]:
            for n in (1, 100, 8192):
                x = P.provision(rate, 437, n)
                assert P.output_capacity(rate, 437, x) == n
                assert P.output_capacity(rate, 437, x-1) == n-1
                assert P.provision(rate, 437, n) >= P.charge(rate, P.Usage(437, n, 122, 34, 90))


def test_cache_variants_and_malformed_counters():
    def count(**kw):
        u = G.Usage()
        u.add(dict(usage=kw))
        return u.result()
    assert count(prompt_tokens=100, completion_tokens=8, prompt_cache_hit_tokens=43,
                 prompt_tokens_details=dict(cached_tokens=43), prompt_cache_miss_tokens=57,
                 completion_tokens_details=dict(reasoning_tokens=4)) == (100, 8, 43, 0, 0)
    assert count(prompt_tokens=100, completion_tokens=8, prompt_cache_miss_tokens=57) == (100, 8, 43, 0, 0)
    assert count(input_tokens=100, output_tokens=9, input_tokens_details=dict(cached_tokens=42,
                 cache_write_tokens=33, cache_write_tokens_details=dict(ttl_30m_tokens=11,ttl_12h_tokens=22))) == (100,9,42,11,22)
    assert count(prompt_tokens=100, completion_tokens=8, prompt_tokens_details=dict(
        cached_tokens=42, cache_write_tokens=16)) == (100,8,42,16,0)
    assert count(prompt_tokens=10, completion_tokens=4, prompt_cache_hit_tokens=12) is None
    assert count(prompt_tokens=10, completion_tokens=4, prompt_cache_hit_tokens=-1) is None
    assert count(prompt_tokens=10, completion_tokens=True) is None
    assert count(prompt_tokens=10, completion_tokens=0.1) is None
    assert count(prompt_tokens=10) is None
    u = G.Usage()
    u.add(dict(type="message_start", message=dict(usage=dict(input_tokens=50,output_tokens=1,
           cache_read_input_tokens=32,cache_creation_input_tokens=18,
           cache_creation=dict(ephemeral_5m_input_tokens=10,ephemeral_1h_input_tokens=8)))))
    assert u.result() is None
    u.add(dict(type="message_delta", usage=dict(output_tokens=18)))
    u.add(dict(type="message_delta", usage=dict(output_tokens=28)))
    assert u.result() == (100,28,32,10,8)
    assert G.explicit_cache({"messages":[{"content":[{"cache_control":{"type":"ephemeral"}}]}]})
    assert not G.explicit_cache({"input":"cache_control", "messages":[{"content":"cache_control"}]})


def test_snapshot_survives_edits_and_clock_change(users, mock_gateway, monkeypatch):
    admin, member, _ = users
    b = browser(admin, "work")
    model = dict(ENTRY, id=FLASH, custom_price=None)
    assert b.post("/api/compute/admin/model", json=model).status_code == 200
    set_policy(b,admin.db,"team",enabled=True)
    grant(b,member,[FLASH])
    monkeypatch.setattr(B, "now", lambda: PEAK)
    req, _, out = B.reserve(member, "center", FLASH, 10000, 2000, 512)
    assert out == 2000
    assert B.totals(admin.db,"team",PEAK)["day_nano"] == 36_000_000
    custom = dict(ENTRY["custom_price"])
    assert b.post("/api/compute/admin/model",json=dict(model,revision=1,custom_price=custom)).status_code == 200
    monkeypatch.setattr(B, "now", lambda: PEAK + 3 * 3600)
    B.finish(req,time.monotonic(),"ok",200,(10000,2000,4000))
    B.finish(req,time.monotonic(),"failed",403)
    for scope in ("team", "center", member.uid):
        for p,_ in B.PERIODS:
            assert B.totals(admin.db,scope,B.now())[p+"_nano"] == 28_160_000
    report = B.report(member.db,member.uid)
    call = report["recent"][0]
    assert call["rate"]["label"] == "高峰" and call["cost_nano"] == 28_160_000
    assert call["cached_tokens"] == 4000 and call["reserved_nano"] == 36_000_000
    assert report["week"][-1]["nano"] == report["models"][0]["nano"] == report["apps"][0]["nano"] == 28_160_000
    assert report["periods"]==[dict(period="高峰", nano=28_160_000, tokens=12000, requests=1,
                                   input=10000, cached=4000, output=2000, estimates=0)]
    rid, _, _ = B.reserve(member, "center", FLASH, 10, 5, 512)
    B.finish(rid,time.monotonic(),"ok",200,(10,5))
    assert B.report(member.db)["used"]["day_nano"] == 29_660_000
    assert {p["period"] for p in B.report(member.db)["periods"]} == {"高峰","不分时"}


def test_fen_admission_shrinks_default_releases_failure_and_keeps_disconnect(users,mock_gateway):
    admin,member,_ = users
    b,_ = provision(admin,member)
    set_policy(b,admin.db,"center",day_fen=1)
    rid,_,cap = B.reserve(member,"center",MODEL,40,None,512)
    assert cap == 60
    with pytest.raises(C.Problem) as err:
        B.reserve(member,"center",MODEL,1,None,512)
    assert err.value.status == 429 and "算力中心今日人民币" in err.value.detail
    B.finish(rid,time.monotonic(),"failed",429)
    assert B.totals(admin.db,"center",B.now())["day_nano"] == 0
    with pytest.raises(C.Problem):
        B.reserve(member,"center",MODEL,40,61,512)
    rid,_,_ = B.reserve(member,"center",MODEL,40,60,512)
    B.finish(rid,time.monotonic(),"interrupted",502)
    assert B.report(admin.db)["recent"][0]["estimated"] == 1
    assert B.totals(admin.db,"team",B.now())["day_nano"] == P.NANO_PER_FEN
    assert B.totals(admin.db,"team",B.now())["parallel"] == 0


def test_unpriced_disabled_and_validation(users, mock_gateway):
    admin,member,_=users
    b=browser(admin,"work")
    model=dict(ENTRY,custom_price=None)
    assert b.post("/api/compute/admin/model",json=model).status_code==422
    assert b.post("/api/compute/admin/model",json=dict(model,enabled=False)).status_code==200
    for invalid in ("0", "-1", "1e2", "0.0000001", "100000", None, 2, True):
        r=b.post("/api/compute/admin/model",json=dict(ENTRY,revision=1,custom_price=dict(ENTRY["custom_price"], input=invalid)))
        assert r.status_code==422
    for invalid in (-1, True, 0.5, "1", 100000001):
        assert b.post("/api/compute/admin/policy",json=dict(B.policy(admin.db,"team"),day_fen=invalid)).status_code==422
    assert b.post("/api/compute/admin/policy",json=dict(B.policy(admin.db,"team"),day_tokens=20)).status_code==422
    assert P.preset("other", FLASH) is None
    assert P.preset("deepseek", FLASH+"-other") is None


def test_one_shared_budget_across_eight_models(users, mock_gateway, monkeypatch):
    admin,member,_=users
    b,m=browser(admin,"work"),browser(member,"work")
    matrix=[
        ("deepseek",FLASH),("anthropic","claude-sonnet-4-6"),("openai","gpt-5.4-mini"),
        ("gemini","gemini-3.5-flash-lite"),("aliyun","qwen3.5-plus"),
        ("zhipu","glm-5.4"),("minimax","MiniMax-M4"),("kimi","kimi-k3.1-pro"),
    ]
    for provider,model in matrix:
        entry=dict(ENTRY,id=model,provider=provider,custom_price=None)
        assert b.post("/api/compute/admin/model",json=entry).status_code==200
    set_policy(b,admin.db,"team",enabled=True,day_fen=15)
    grant(b,member,[model for _,model in matrix])
    monkeypatch.setattr(B,"now",lambda:PEAK)
    expected=0
    for provider,model in matrix:
        assert m.post("/api/compute/play",json=dict(model=model,text="synthetic")).status_code==200
        cost=P.charge(rated(provider,model),P.Usage(12,5))
        expected+=cost
        log=m.get("/api/compute").json()["report"]
        assert log["recent"][0]["cost_nano"]==cost
        assert log["used"]["day_nano"]==expected
    assert len(mock_gateway)==8
    totals=b.get("/api/compute/admin").json()
    assert totals["used"]["team"]["day_nano"]==totals["used"]["center"]["day_nano"]==expected
    assert len(totals["report"]["models"])==8
    assert sum(item["nano"] for item in totals["report"]["periods"])==expected
    set_policy(b,admin.db,"team",day_fen=1)
    with pytest.raises(C.Problem) as err:
        B.reserve(member,"center","claude-sonnet-4-6",1000,1000,4096)
    assert err.value.status==429 and "全团队今日人民币" in err.value.detail
    cheap,_,_=B.reserve(member,"center",FLASH,1000,500,4096)
    B.finish(cheap,time.monotonic(),"ok",200,(1000,500))
    assert B.totals(admin.db,"team",PEAK)["day_nano"]==expected+6_000_000


def test_same_request_price_changes_at_noon(users,mock_gateway,monkeypatch):
    admin,member,_=users
    b=browser(admin,"work")
    assert b.post("/api/compute/admin/model",json=dict(ENTRY,id=FLASH,custom_price=None)).status_code==200
    set_policy(b,admin.db,"team",enabled=True,day_fen=5)
    grant(b,member,[FLASH])
    clock=stamp("2026-12-21","11:59:59")
    monkeypatch.setattr(B,"now",lambda:clock)
    rid,_,_=B.reserve(member,"center",FLASH,10000,2000,512)
    clock+=1
    B.finish(rid,time.monotonic(),"ok",200,(10000,2000,4000))
    rid,_,_=B.reserve(member,"center",FLASH,10000,2000,512)
    B.finish(rid,time.monotonic(),"ok",200,(10000,2000,4000))
    log=B.report(admin.db)
    assert log["used"]["day_nano"]==42_240_000
    assert {item["period"]:item["nano"] for item in log["periods"]}=={"高峰":28160000,"空闲":14080000}
    with pytest.raises(C.Problem):
        B.reserve(member,"center",FLASH,10000,2000,512)
    clock=stamp("2026-12-22","00:00:00")
    used=B.totals(admin.db,"team",clock)
    assert used["day_nano"]==0 and used["week_nano"]==used["month_nano"]==42240000


def test_upgrade_is_idempotent_and_does_not_reprice(users,mock_gateway):
    admin,member,_=users
    db=admin.db
    b,_=provision(admin,member)
    with C.transaction(db):
        db.execute("UPDATE compute_policies SET day_tokens=200000,week_tokens=500000,month_tokens=1000000 WHERE id='team'")
        db.execute("UPDATE compute_policies SET day_tokens=100000,week_tokens=350000,month_tokens=800000 WHERE id!='team'")
        # Reconstruct exactly the pre-upgrade table shapes without re-creating users.
        for table,columns in (("compute_models",["custom_price"]), ("compute_policies",["day_fen","week_fen","month_fen"]),
                              ("compute_calls",["cost_nano","reserved_nano","price_snapshot","cached_tokens","write_tokens","long_write_tokens"])):
            for col in columns:
                db.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
        db.execute("UPDATE compute_models SET id=? WHERE id=?",(FLASH, MODEL))
        C.insert(db,"compute_calls",dict(id="old",uid=member.uid,app="center",model=FLASH,
                started=OFF,finished=OFF+1,state="ok",units=12_000,input_tokens=10_000,output_tokens=2000))
    C.init()
    assert B.policy(db,"team")["day_fen"] == 70 and B.policy(db,"team")["week_fen"] == 175
    assert B.policy(db,"team")["month_fen"] == 350
    assert B.policy(db,member.uid)["week_fen"] == 123 and B.policy(db,member.uid)["month_fen"] == 280
    assert C.one(db,"SELECT cost_nano,estimated FROM compute_calls WHERE id='old'")==dict(cost_nano=18_000_000,estimated=1)
    set_policy(b, db, "team", day_fen=9000)
    C.init()
    assert B.policy(db, "team")["day_fen"] == 9000 and B.policy(db, "team")["revision"] == 3
    assert B.initial_fen(1)==1 and B.initial_fen(0)==0
