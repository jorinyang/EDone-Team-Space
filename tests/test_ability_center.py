"""No live credentials, network access or upstream code in these tests."""
import base64
import json
import re
from datetime import date
from pathlib import Path

import pytest

from conftest import C, call
from server import abilities, app, curation, discovery, protocol, skillpack, suite_catalog


def rpc(c, method, params=None, suite=None):
    return protocol.handle(c, dict(id=17, jsonrpc="2.0", method=method, params=params or {}), suite=suite)


def checked(fn, status=422):
    with pytest.raises(C.Problem) as error:
        fn()
    assert error.value.status == status


def test_opensource_catalog_and_details(users):
    c = users[1]
    listed = call(c, "oss.list")
    assert len(listed["categories"]) == 4
    items = listed["items"]
    ids = [r["id"] for r in items]
    assert len(set(ids)) == listed["total"] == 15
    assert date.fromisoformat(listed["stars_as_of"])
    assert all(type(r["stars"]) is int and r["stars"] >= 0 for r in items)
    assert items == sorted(items, key=lambda r: (-r["stars"], r["repo"].casefold()))
    assert call(c, "oss.list", limit=3, offset=2)["items"] == items[2:5]
    for category in listed["categories"]:
        matches = [r for r in items if r["category"] == category]
        assert call(c, "oss.list", category=category)["items"] == matches
    matches = call(c, "oss.list", q="a")["items"]
    assert len(matches) > 1 and matches == [r for r in items if r in matches]
    assert call(c, "oss.list", q="Three.js")["items"][0]["id"] == "three-js"
    for query, key, name, repo in [
        ("Ocra", "orca", "Orca", "stablyai/orca"),
        ("Orca", "orca", "Orca", "stablyai/orca"),
        ("T3 Code", "t3-code", "T3 Code", "pingdotgg/t3code"),
        ("t3code", "t3-code", "T3 Code", "pingdotgg/t3code"),
    ]:
        result = call(c, "oss.list", q=query, category="智能体工具")
        assert [(r["id"], r["name"], r["repo"]) for r in result["items"]] == [(key, name, repo)]
    assert call(c, "oss.list", category="不存在")["total"] == 0
    public = Path(__file__).resolve().parents[1] / "web/public"
    notices = (public / "assets/oss/NOTICE.txt").read_text(encoding="utf-8")
    demos = {"three-js": "https://threejs.org/examples/webgl_materials_car.html",
             "ui-ux-pro-max-skill": "https://uupm.cc/#styles"}
    featured = {"rea", "ego-lite", "blurt", "sub2api", *demos}
    for item in items:
        entry = call(c, "oss.get", id=item["id"])
        assert entry["stars"] == item["stars"] and entry["stars_as_of"] == listed["stars_as_of"]
        assert entry["url"] == "https://github.com/" + entry["repo"]
        pinned = entry["url"] + "/blob/" + entry["commit"] + "/"
        assert entry["readme"].startswith(pinned) and entry["readme"].split("/")[-1].startswith("README")
        assert re.fullmatch("[a-f0-9]{40}", entry["commit"])
        key = item["id"]
        assert ("readme_image" in entry) == (key in featured)
        readme = entry.get("readme_image", entry["image"])
        assert readme["source"].startswith(pinned)
        assert readme["src"] == f"/assets/oss/{key}.webp"
        check_preview(public, notices, readme)
        if key in featured:
            image = entry["image"]
            assert image["src"] == f"/assets/oss/{key}-feature.webp"
            assert image["source"] != readme["source"]
            if key in demos:
                assert image["source"] == demos[key]
            else:
                assert image["source"].startswith(pinned)
            check_preview(public, notices, image)
        assert len(entry["features"]) >= 3
        for value in [entry["audience"], entry["summary"], *entry["features"], entry["example"], entry["note"]]:
            assert re.search("[一-龥]", value)
    checked(lambda: call(c, "oss.get", id="missing"), 404)


def check_preview(public, notices, image):
    assert image["source"] in notices and re.search("[一-龥]", image["alt"])
    data = (public / image["src"].lstrip("/")).read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    assert len(data) == int.from_bytes(data[4:8], "little") + 8


def test_oss_stars_refresh_keeps_previous_snapshot_on_failure(tmp_path, monkeypatch):
    from deployment import refresh_oss_stars as sync

    monkeypatch.setattr(sync, "SERVER", tmp_path)
    (tmp_path / "library_projects.json").write_text('[{"repo":"a/b"},{"repo":"c/d"}]')
    snapshot = tmp_path / "library_stars.json"
    snapshot.write_text("previous")
    replies = iter([("a/b", 0), ("c/d", -1), ("a/b", 5), ("c/d", 0)])

    def metadata(command, timeout):
        repo, stars = next(replies)
        assert command[-1] == "repos/" + repo
        return json.dumps(dict(full_name=repo, stargazers_count=stars)).encode()

    monkeypatch.setattr(sync.subprocess, "check_output", metadata)
    with pytest.raises(ValueError):
        sync.refresh()
    assert snapshot.read_text() == "previous"
    sync.refresh()
    assert json.loads(snapshot.read_text())["stars"] == {"a/b": 5, "c/d": 0}


def test_directory_search_and_paging(users):
    c = users[1]
    call(c, "connector.publish", title="示例", endpoint="https://demo.invalid/mcp",
         description="目录示例", instructions="", confirm_team=True)
    first = call(c, "connector.list", limit=1)
    assert first["total"] == 3
    assert first["items"][0]["suite"] == "contest"
    assert call(c, "connector.list", offset=1, limit=1)["items"][0]["suite"] == "catering"
    assert call(c, "connector.list", offset=2, limit=1)["items"][0]["title"] == "示例"
    for term, key in (("路演", "contest"), ("供应链", "catering"), ("餐饮", "catering")):
        row = call(c, "connector.list", q=term)["items"][0]
        details = call(c, "connector.get", id=row["id"])
        assert row["suite"] == key and details["endpoint"].endswith("/mcp/" + key)
        assert details["config"]["mcpServers"][row["id"]]["url"] == details["endpoint"]
        assert details["tools"] == len(details["methods"])
        checked(lambda: call(c, "connector.publish", title="重复", endpoint=details["endpoint"],
                             description="重复", instructions="", confirm_team=True), 409)


@pytest.mark.parametrize("suite,count", [("contest", 24), ("catering", 34)])
def test_guides_and_protocol_isolation(users, suite, count):
    _, user, _ = users
    c = C.Context(user.db, user.user, "mcp")
    reply = rpc(c, "initialize", suite=suite)["result"]
    assert reply["serverInfo"]["name"] == "edone-" + suite
    assert set(reply["capabilities"]) == {"tools"}
    tools = rpc(c, "tools/list", suite=suite)["result"]["tools"]
    expected = {n for n in C.TOOLS if n.startswith(suite + ".")}
    assert {t["name"] for t in tools} == expected
    for name in expected:
        x = rpc(c, "tools/call", dict(name=name, arguments=discovery.example(C.TOOLS[name])), suite)
        assert not x["result"]["isError"], x
    assert len(rpc(c, "tools/list")["result"]["tools"]) == 4
    for name in ["session.list", "edone.catalog", ("contest" if suite == "catering" else "catering") + ".catalog"]:
        assert rpc(c, "tools/call", {"name": name}, suite)["result"]["isError"]
    for name in ("skills/list", "resources/list", "skills/get", "resources/read"):
        assert rpc(c, name, suite=suite)["error"]["code"] == -32003
    restricted = C.Context(user.db, user.user, "mcp", scopes=["session.list"])
    assert not rpc(restricted, "tools/list", suite=suite)["result"]["tools"]
    assert rpc(restricted, "tools/call", {"name": suite + ".catalog"}, suite)["result"]["isError"]
    rows = call(c, suite + ".catalog")
    assert rows["total"] == count == len(set(r["id"] for r in rows["items"]))
    for row in rows["items"]:
        work = call(c, suite + ".guide", task=row["id"])
        assert not work["ready"] and work["missing"] == work["inputs"]
        assert len(work["steps"]) == 3 and work["check"] in work["worksheet"]
        assert call(c, suite + ".guide", task=row["id"], facts={k: "样本" for k in work["inputs"]})["ready"]
    checked(lambda: call(c, suite + ".guide", task=rows["items"][0]["id"], facts={"不适用": "内容"}))


def pack(name):
    return {"SKILL.md": f"---\nname: {name}\ndescription: 单元测试\n---\n只读示例。".encode()}


def test_curated_selection_blocks_stale_paths_and_honors_withdrawal(users, monkeypatch):
    admin, c, _ = users
    db = admin.db
    db.execute("ATTACH DATABASE ':memory:' AS kb")
    db.execute("CREATE TABLE kb.docs(id TEXT PRIMARY KEY, restricted INTEGER)")
    db.execute("CREATE TABLE kb.imported_skills(id TEXT PRIMARY KEY,meta TEXT,sources TEXT,normalized TEXT)")
    db.execute("INSERT INTO kb.docs VALUES('shown',0)")
    keep, old = [skillpack.manifest(pack(k)) for k in ("answer", "old-test")]
    for item in (keep, old):
        db.execute("INSERT INTO kb.imported_skills VALUES(?,?,?,?)", (item["id"], json.dumps(item), '["shown"]', ''))
    tpl = pack("new-test")
    meta = skillpack.manifest(tpl)
    src = dict(curation.SOURCES[0], repo="example/repo-test", digest=meta["digest"])
    monkeypatch.setattr(curation, "SOURCES", (src,))
    folder = C.ROOT / "ability-library-v1"
    assert call(c, "skill.list")["total"] == 2
    assert curation.aliases(folder) == {}
    folder.mkdir()
    (folder / "selection.json").write_text(json.dumps(dict(schema=1, keep=[keep["id"]], aliases={"contest.program": ["old-test"]})))
    archive = folder / (meta["id"] + ".zip")
    checked(lambda: call(c, "skill.list"), 503)
    archive.write_bytes(skillpack.make_zip(tpl))
    assert call(c, "contest.guide", task="old-test")["id"] == "program"
    assert call(c, "connector.list", q="old-test")["items"][0]["suite"] == "contest"
    for viewer in (c, admin, C.Context(db, c.user, "mcp")):
        assert {x["name"] for x in call(viewer, "skill.list")["items"]} == {"answer", "new-test"}
        assert call(viewer, "skill.list", q="repo-test")["total"] == 1
        for method in ("skill.download", "skill.manifest"):
            checked(lambda: call(viewer, method, id=old["id"]), 404)
        uri = skillpack.protocol_skill(old)["uri"]
        assert uri not in json.dumps(rpc(viewer, "skills/list"))
        assert "error" in rpc(viewer, "skills/get", {"uri": uri})
        checked(lambda: call(viewer, "skill.read", uri=uri), 404)
    assert call(admin, "skill.review_list")["total"] == 2
    for name in ("repo-test", "new-test", "old-test", "answer"):
        checked(lambda: call(c, "skill.upload", filename="SKILL.md", confirm_team=True,
                             content=pack(name)["SKILL.md"].decode() + "new"), 409)
    raw = call(c, "skill.download", id=meta["id"], inline=True)["base64"]
    assert base64.b64decode(raw) == archive.read_bytes()
    archive.write_bytes(skillpack.make_zip(pack("wrong")))
    checked(lambda: call(c, "skill.download", id=meta["id"]), 409)
    call(admin, "skill.withdraw", id=meta["id"])
    checked(lambda: abilities.skill_row(c, meta["id"]), 404)
    assert call(c, "skill.list")["total"] == 1


def test_contest_upstream_changes_and_progress(users):
    c = users[1]
    entries = [dict(task=t, confirmed=True, owner="甲", version="v2", evidence="示例附件") for t in ("rules","evidence","storyboard")]
    entries[2]["based_on"] = dict(rules="v2", evidence="v1")
    assert not call(c, "contest.handoff", stage="roadshow", items=entries)["ready"]
    entries[2]["based_on"]["evidence"] = "v2"
    assert call(c, "contest.handoff", stage="roadshow", items=entries)["ready"]
    entries[0]["confirmed"] = False
    assert not call(c, "contest.handoff", stage="roadshow", items=entries)["items"][-1]["ready"]
    r = dict(entrant="A", scene="S1", revision=1, status="active", due="2027-02-12", owner="一组")
    data = call(c, "contest.board", as_of="2027-02-13", entries=[dict(r, revision=2, status="done"), r, r, dict(r, scene="S2")])
    assert data["total"] == 2 and data["entrants"] == 1 and data["overdue"] == 2
    assert data["counts"] == dict(missing=1, active=1)
    checked(lambda: call(c, "contest.board", as_of="2027-02-12", entries=[r, dict(r, status="done")]))
    sheet = discovery.example(C.TOOLS["contest.runsheet"])
    assert call(c, "contest.runsheet", **sheet)["end"] == "09:26"
    checked(lambda: call(c, "contest.runsheet", **dict(sheet, start="23:58")))


def test_contest_scoring(users):
    c = users[1]
    data = discovery.example(C.TOOLS["contest.score"])
    a = data["entries"][0]
    data["entries"].append(dict(a, work="B"))
    data["entries"][0]["ballots"].append(dict(judge="J2", recused=True))
    result = call(c, "contest.score", **data)
    assert result["ready"] and result["review_ties"]
    assert all(row["score"] == 86 and row["rank"] == 1 for row in result["items"])
    scarce = call(c, "contest.score", **dict(data, quorum=2))
    assert not scarce["ready"] and all(row["rank"] is None for row in scarce["items"])
    checked(lambda: call(c, "contest.score", **dict(data, weights={"价值": 50})))
    checked(lambda: call(c, "contest.score", **dict(data, maximum=8)))
    a["ballots"].append(a["ballots"][0])
    checked(lambda: call(c, "contest.score", **data))


def test_catering_controls(users):
    c = users[1]
    order = discovery.example(C.TOOLS["catering.order"])
    assert call(c, "catering.order", **order)["next"] == "stock"
    assert call(c, "catering.order", **order, stock_checked=True)["next"] == "forecast"
    order["items"][0]["capacity"] = 20
    result = call(c, "catering.order", **order, stock_checked=True, forecast_checked=True)
    assert result["next"] == "capacity" and not result["submitted"] and result["items"][0]["packs"] == 5
    checked(lambda: call(c, "catering.order", **order, forecast_checked=True))
    for price, status in ((80,"退回复核"), (105,"正常"), (115,"需确认"), (116,"退回复核")):
        q = call(c, "catering.quote", sku="A", unit="盒", price=price, history=[400,99,100])
        assert q["status"] == status and q["baseline"] == 100
    assert call(c, "catering.quote", sku="A", unit="盒", price=8, history=[])["status"] == "人工核价"
    checked(lambda: call(c, "catering.campaign", channel="甲", orders=10, refunded=3, redeemed=8, net_received=5, unit_cost=2, promotion=1))
    checked(lambda: call(c, "catering.roster", shift="早", posts=[dict(role="甲", required=2, assigned=["A", "A"])]))
    assert call(c, "catering.menu", dishes=[dict(name="赠品", quantity=2, received=0, food=1, packing=0, extra=0)])["margin_pct"] is None
