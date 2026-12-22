"""Skill reviews use generated packages, an isolated catalog and in-process MCP."""
import pytest
from conftest import C, call
from server import protocol, skillpack


CONTENT = "---\nname: checklist\ndescription: 核对清单\n---\n检查每条任务是否有负责人。"
UPLOAD = dict(filename="SKILL.md", content=CONTENT, confirm_team=True)
PROOF = dict(maintainer="维护者", scenario="清单检查", example_input="任务 A，任务 B",
             example_output="任务 B 缺少负责人", outcome="逐项核对，漏填数为 1")


def assess(admin, key, decision, revision=0, **extra):
    args = dict(id=key, decision=decision, revision=revision, confirmed=True, reason="管理员判断记录")
    return call(admin, "skill.review", **{**args, **extra})


def test_review_access_confirmation_and_evidence(users):
    admin, member, editor = users
    key = call(member, "skill.upload", **UPLOAD)["id"]
    entry = call(admin, "skill.review_list", q=key, decision="pending")["items"][0]
    assert entry["revision"] == 0 and not entry["evidence"]
    for actor in (member, editor, C.Context(admin.db, admin.user, "mcp")):
        with pytest.raises(C.Problem) as exc:
            call(actor, "skill.review_list")
        assert exc.value.status == 403
        with pytest.raises(C.Problem) as exc:
            assess(actor, key, "pending")
        assert exc.value.status == 403
    for args in ({}, {**PROOF, "confirmed": False}, {**PROOF, "scenario": " "},
                 {**PROOF, "outcome": "a" * 601}, {**PROOF, "example_input": "token=" + "x" * 30}):
        with pytest.raises(C.Problem) as exc:
            assess(admin, key, "verified", **args)
        assert exc.value.status == 422
    assert assess(admin, key, "verified", **PROOF)["revision"] == 1
    assert call(member, "skill.list", kind="pending")["total"] == 0
    item = call(member, "skill.list", kind="verified", q="CHECKLIST")["items"][0]
    assert item["verified"] == PROOF and "evidence" not in item
    assert call(admin, "skill.review_list", decision="verified")["items"][0]["evidence"]["reason"] == "管理员判断记录"
    with pytest.raises(C.Problem) as exc:
        assess(admin, key, "pending", revision=0)
    assert exc.value.status == 409
    updated = call(member, "skill.upload", **{**UPLOAD, "content": CONTENT + "\n列出缺失项。"})
    assert updated["id"] != key
    assert call(member, "skill.list", kind="pending")["items"][0]["id"] == updated["id"]
    assert call(admin, "skill.review_list", q="checklist", limit=1, offset=1)["total"] == 2


def test_demo_version_is_hidden_from_all_distribution_channels(users):
    admin, member, _ = users
    key = call(member, "skill.upload", **UPLOAD)["id"]
    uri = call(member, "skill.manifest", id=key)["manifest"]["uri"]
    mcp = C.Context(admin.db, admin.user, "mcp")

    def rpc(method, **params):
        return protocol.handle(mcp, dict(jsonrpc="2.0", id=1, method=method, params=params))

    assert not assess(admin, key, "demo")["installable"]
    assert call(admin, "skill.review_list", decision="demo")["items"][0]["id"] == key
    for actor in (member, admin, mcp):
        assert call(actor, "skill.list")["total"] == 0
        for name, args in (("skill.manifest", dict(id=key)), ("skill.download", dict(id=key)),
                           ("skill.read", dict(uri=uri))):
            with pytest.raises(C.Problem) as exc:
                call(actor, name, **args)
            assert exc.value.status == 404
    assert rpc("skills/list")["result"]["skills"] == []
    assert rpc("resources/list")["result"]["resources"] == []
    assert "error" in rpc("skills/get", uri=uri)
    assert "error" in rpc("resources/read", uri=uri)
    with pytest.raises(C.Problem) as exc:
        call(member, "skill.upload", **UPLOAD)
    assert exc.value.status == 409
    limited = C.Context(admin.db, admin.user, scopes=["skill.list","skill.manifest","skill.review","skill.review_list"])
    with pytest.raises(C.Problem) as exc:
        assess(limited, key, "pending", revision=1)
    assert exc.value.status == 403
    assert assess(admin, key, "pending", revision=1)["installable"]
    assert rpc("resources/read", uri=uri)["result"]["contents"][0]["text"] == CONTENT
    assert call(member, "skill.download", id=key)["size"] > 0
    assess(admin, key, "demo", revision=2)
    call(member, "skill.withdraw", id=key)
    assert call(admin, "skill.review_list")["total"] == 0


def test_imported_skill_uses_only_visible_sources(users):
    admin, member, _ = users
    db = admin.db
    db.executescript("""
        ATTACH DATABASE ':memory:' AS kb;
        CREATE TABLE kb.docs(id TEXT PRIMARY KEY, restricted INTEGER);
        CREATE TABLE kb.imported_skills(id TEXT PRIMARY KEY, meta TEXT, sources TEXT, normalized TEXT);
        INSERT INTO kb.docs VALUES ('public',0),('private',1);
    """)
    meta = skillpack.manifest({"SKILL.md": CONTENT.encode()})
    db.execute("INSERT INTO kb.imported_skills VALUES(?,?,?,?)",
               (meta["id"], C.dump(meta), C.dump(["private"]), ""))
    assert call(admin, "skill.review_list")["items"][0]["restricted"]
    from server import compute_features as compute
    feature = next(f for f in compute.FEATURES.values() if f.source == "skill")
    with pytest.raises(C.Problem, match="受限资料"):
        compute.check_source(admin, feature, compute.Source(id=meta["id"]))
    for actor in (member, C.Context(db,admin.user,"mcp"), C.Context(db,admin.user,scopes=["skill.list"])):
        assert call(actor, "skill.list")["total"] == 0
    with pytest.raises(C.Problem):
        assess(admin, meta["id"], "verified", **PROOF)
    with pytest.raises(C.Problem):
        call(member, "skill.upload", **UPLOAD)
    db.execute("UPDATE kb.imported_skills SET sources=?", (C.dump(["private","public","public"]),))
    assert call(member, "skill.list", kind="imported")["items"][0]["sources"] == ["public"]
    assert call(admin, "skill.review_list")["items"][0]["sources"] == ["private","public"]
    assert call(C.Context(db,admin.user,"mcp",scopes=["skill.list"]), "skill.list")["items"][0]["sources"] == []
    assess(admin, meta["id"], "verified", **PROOF)
    assert call(member, "skill.list", kind="verified")["total"] == 1
    db.execute("UPDATE skill_reviews SET digest='different'")
    assert call(member, "skill.list")["total"] == 0
