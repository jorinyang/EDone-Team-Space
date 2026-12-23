"""Focused controls plus end-to-end tests against a fresh synthetic workspace."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from bridge import edone_history as history
from demo import handoff_evidence as ev


def sample():
    first, second = ev.selected_history()
    events = first["events"] + second["events"]
    docs = [dict(id="example", part=1, content="案例")]
    source = dict(id="s_dsh", version=2, sha=ev.digest(history.render(events)))
    material = dict(id="s_kb", version=1, sha=ev.digest(ev.encode(docs)))
    expected = ev.basis(events, source, docs, material)
    return dict(events=events, knowledge=docs, evidence=expected)


def test_projection_rejects_shortened_critical_event_even_after_valid_file_digest():
    packet = sample()
    basis = packet["evidence"]
    items = []
    for key in ("source", "material"):
        ref = basis[key]
        items.append(dict(src=ref["id"], sha=ref["sha"], version=ref["version"], local_excerpt=True))
    items[0]["events"] = packet["events"]
    items[1]["body"] = ev.encode(packet["knowledge"])

    def read():
        text = "\n".join(map(ev.encode, items))
        return ev.projection(text, dict(sha256=ev.digest(text),
                                        window=dict(bytes_after=len(text.encode()), available_bytes=50000)), basis)

    items[0]["events"][1]["text"] = "初稿节选"
    assert read()["evidence"] == basis
    for event in items[0]["events"]:
        if event["kind"] in ev.CRITICAL:
            previous = event["text"]
            event["text"] = previous[:1]
            with pytest.raises(ev.Blocked, match="required evidence"):
                read()
            event["text"] = previous
    items[1]["body"] += " "
    with pytest.raises(ev.Blocked, match="knowledge excerpt"):
        read()
    items[1]["body"] = ev.encode(packet["knowledge"])
    items[0]["source_version"] = 3
    with pytest.raises(ev.Blocked, match="stale version"):
        read()


def test_verifier_requires_both_workers_and_original_citations():
    packet = sample()
    basis = packet["evidence"]
    outputs = [ev.produce(role, deepcopy(packet)) for role in ev.ROLES]
    ev.verify(outputs, basis)
    for invalid in (outputs[:1], outputs[:1] * 2):
        with pytest.raises(ev.Blocked, match="missing or duplicate"):
            ev.verify(invalid, basis)
    with pytest.raises(ev.Blocked, match="wrong order"):
        ev.verify(outputs[::-1], basis)
    for role, output in zip(ev.ROLES, reversed(outputs)):
        with pytest.raises(ev.Blocked, match="wrong submitting role"):
            ev.submitted(role, {"role": role}, output)
    changed = deepcopy(outputs)
    changed[1]["citations"]["pins"].pop(1)
    with pytest.raises(ev.Blocked, match="citation"):
        ev.verify(changed, basis)
    outputs[1]["content"]["rows"][1]["status"] = "按期"
    with pytest.raises(ev.Blocked, match="dashboard mismatch"):
        ev.verify(outputs, basis)


@pytest.mark.parametrize("scenario,state,workflow", [
    ("preview", "waiting", "waiting"), ("return", "returned", "stopped"),
    ("withdraw", "blocked", "stopped"), ("replace", "blocked", "stopped"),
    ("detach", "blocked", "stopped"), ("tamper", "blocked", "stopped"), ("accept", "archived", "done"),
])
def test_handoff_lab(tmp_path, scenario, state, workflow):
    # server.core is already imported by pytest. The demo must own its process and DB.
    path = tmp_path / "report.json"
    env = dict(os.environ, PYTHONUTF8="1", EDONE_MCP_TOKEN="unused-test-marker")
    result = subprocess.run([sys.executable, "-m", "demo.handoff_lab", "--scenario", scenario,
                             "--report", str(path)], cwd=Path(__file__).resolve().parents[1],
                            env=env, capture_output=True, timeout=90, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    raw = path.read_text(encoding="utf-8")
    assert "unused-test-marker" not in raw and "Bearer " not in raw and str(tmp_path) not in raw
    report = json.loads(raw)
    assert report["synthetic"] and report["workflow"] == workflow
    assert report["states"][-1] == state
    assert report["states"].index("verified") < report["states"].index("waiting")
    assert len({r["target"] for r in report["receipts"]}) == 2
    for receipt in report["receipts"]:
        role = receipt["role"]
        actions = [s.split(":")[-1] for s in report["states"] if s.startswith(role + ":")]
        assert actions == ["received", "running", "submitted"]
        w = receipt["window"]
        assert w["mode"] == "local_excerpt"
        assert w["bytes_after"] <= w["available_bytes"] < w["bytes_before"]
        assert receipt["preflight"] == ["needs_window", "needs_local_compaction", "tiny_blocked"]
    assert [v["version"] for v in report["events"]] == [1, 1, 2, 2, 2, 2, 2, 2]
    assert report["events"][2]["text"] == ev.CORRECTION
    if scenario in ("withdraw", "replace"):
        assert len(report["revocations"]) == 2
        assert all(r["old_read_denied"] and r["old_projection_cleared"] for r in report["revocations"])
    if scenario == "replace":
        assert all(r["available_version"] == 3 and not r["auto_attached"] for r in report["revocations"])
    if scenario == "detach":
        revocation, = report["revocations"]
        assert not revocation["old_read_denied"]
        assert revocation["old_edge_denied"] and revocation["old_projection_cleared"]
    if scenario == "tamper":
        assert report["blocked"] == "output changed"
    if scenario == "accept":
        assert [r["submitted_sha"] for r in report["receipts"]] == report["archive"]["outputs"]
        assert report["review"]["seal"] == report["archive"]["seal"]
        assert report["archive"]["seal"] == ev.verify(report["outputs"], report["evidence"])
        assert report["archive"]["outputs"] == [ev.digest(ev.encode(o)) for o in report["outputs"]]
    else:
        assert report["archive"] is None
