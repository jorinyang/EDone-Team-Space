"""Check diagram actions against the same registrations used by the workbench."""
import json

from handbook import build
from server import core


def test_collaboration_diagrams_cover_current_actions(users):
    routes = {r["id"]: r for r in json.loads(build.read("journeys.json"))}
    expected = {
        "memory": ("memory.start", "memory.record", "memory.checkpoint", "memory.share",
                   "memory.section", "context.pending"),
        "collab": ("collab.configure", "collab.confirm", "collab.claim", "collab.submit",
                   "collab.review", "collab.decide", "collab.execute"),
        "revoke": ("memory.revoke", "context.pending", "context.receipt",
                   "context.receipt", "context.removals", "memory.outgoing"),
        "rights": (None, "memory.revoke", "collab.withdraw", "collab.cancel_action"),
    }
    for route, actions in expected.items():
        steps = routes[route]["steps"]
        assert len(steps) == len(actions)
        for step, action in zip(steps, actions):
            assert step["dest"] and step["op"] and "ref" not in step
            if action:
                names = step["tool"].split(" · ")
                assert action in names and all(name in core.TOOLS for name in names)
    assert "REMOVE_CONTEXT" in routes["revoke"]["steps"][1]["op"]
    assert "独立授权" in routes["revoke"]["steps"][-1]["act"]
    # URLs are stable even when new use cases are added to the panorama.
    assert routes["meeting"]["steps"][22]["go"] == "compute"
    assert [s["go"] for s in routes["meeting"]["steps"][23:25]] == ["memory", "collab"]
    assert routes["version"]["steps"][6]["go"] == "revoke"
    assert routes["version"]["steps"][5]["go"] == "collab"
    assert routes["permit"]["steps"][1]["go"] == "rights"
    assert "collab.stop_run" in routes["rights"]["steps"][-1]["tool"]


def test_published_map_matches_source_and_reaches_workspaces():
    html = build.build()
    assert (build.root.parent / "docs" / "flows.html").read_text(encoding="utf8") == html
    assert "memory&view=removals" in html and "memory&view=incoming" in html
    assert "memory&view=outgoing" in html and "REMOVE_CONTEXT" in html
