"""Only synthetic bot data. The privileged gate never executes PR files."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "codex_gate", Path(__file__).resolve().parents[1] / ".github/review/check.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
SHA = "a" * 40


def comment(code=None, security=None, info=None):
    ok = dict(status="completed", commit_sha=SHA, has_any_findings=False,
              has_unresolved_findings=False)
    state = dict(code_review={**ok, **(code or {})},
                 security_review={**ok, "has_any_findings": None,
                                  "has_unresolved_findings": None, **(security or {})})
    detail = {**dict(status="completed", pullRequestNumber=42, headSha=SHA,
                     repository=gate.REPO), **(info or {})}
    body = ("<!-- codex-pull-request-review-summary -->\r\n"
            f"<!-- codex-review-state:v1 {json.dumps(state)} -->\r\n"
            f"<!-- codex-security-review:v1 {json.dumps(detail)} -->")
    return dict(user=dict(id=gate.BOT, type="Bot"), body=body,
                performed_via_github_app=dict(id=gate.APP))


def test_require_two_matching_reviews():
    def decision(*rows):
        return gate.decision(rows, 42, SHA)[0]
    assert decision(comment()) == "pending"
    assert decision(comment(security=dict(has_any_findings=False, has_unresolved_findings=False))) == "success"
    assert gate.decision([comment()], 42, SHA, SHA)[0] == "success"
    assert gate.decision([comment()], 42, SHA, "old")[0] == "pending"
    for change in (dict(has_any_findings=True), dict(status="running"), dict(commit_sha="old")):
        assert gate.decision([comment(security=change)], 42, SHA, SHA)[0] != "success"
    assert decision() == decision(comment(), comment()) == "pending"
    for bad in [dict(user=dict(id=gate.BOT, type="User")), dict(user=dict(id=1, type="Bot")),
                dict(performed_via_github_app=None), dict(performed_via_github_app=dict(id=22))]:
        assert decision({**comment(), **bad}) != "success"
    for field in ("has_any_findings", "has_unresolved_findings"):
        assert decision(comment(code={field: True})) == "failure"
        assert decision(comment(security={field: True})) == "failure"
        assert decision(comment(code={field: None})) == "failure"
    for key in ("code", "security"):
        for change in (dict(commit_sha="old"), dict(status="failed"), dict(status="in_progress")):
            assert decision(comment(**{key: change})) != "success"
    for change in (dict(headSha="old"), dict(repository="elsewhere"),
                   dict(status="pending"), dict(pullRequestNumber=7)):
        assert decision(comment(info=change)) != "success"
    row = comment()
    for body in (row["body"].split("\r\n")[0], row["body"].replace("v1 ", "v2 "),
                 row["body"].replace("v1 ", "v1 ["), row["body"] + "\n" + row["body"]):
        assert decision({**row, "body": body}) == "failure"


def test_status_only_for_current_head(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", gate.REPO)
    pr = dict(state="open", base=dict(ref="main", repo=dict(full_name=gate.REPO)),
              head=dict(sha=SHA))
    for changed, expected in ((pr, ["pending", "success"]),
                              ({**pr, "head": dict(sha="b" * 40)}, ["pending"]),
                              ({**pr, "state": "closed"}, ["pending"])):
        clean = comment(security=dict(has_any_findings=False, has_unresolved_findings=False))
        with patch.object(gate, "api", side_effect=[pr, {}, [clean], changed, {}]) as api:
            gate.evaluate(42)
            posts = [call.args for call in api.call_args_list if len(call.args) == 2]
            assert [data["state"] for _, data in posts] == expected
            assert all(url == "statuses/" + SHA and data["context"] == gate.STATUS
                       for url, data in posts)
    with patch.object(gate, "api", return_value={**pr, "state": "closed"}) as api:
        gate.evaluate(42)
        api.assert_called_once_with("pulls/42")


def test_private_security_report_only_from_authorized_dispatch(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", gate.REPO)
    monkeypatch.setenv("GITHUB_ACTOR", "maintainer")
    monkeypatch.setenv("CONFIRMED_SHA", SHA)
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    pr = dict(state="open", base=dict(ref="main", repo=dict(full_name=gate.REPO)), head=dict(sha=SHA))
    for role, result in (("admin", "success"), ("read", "pending")):
        with patch.object(gate, "api", side_effect=[pr, {}, dict(permission=role), [comment()], pr, {}]) as api:
            gate.evaluate(42)
            assert api.call_args.args[1]["state"] == result
