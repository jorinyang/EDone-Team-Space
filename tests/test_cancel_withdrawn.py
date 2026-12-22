"""A withdrawn checklist cannot be reused, but its scheduled events can be cancelled."""
from datetime import datetime

import pytest

from conftest import C, call
from server import scheduling
from test_contributions import prepare, submit


@pytest.mark.parametrize("kind", ["event", "milestone"])
def test_cancel_after_source_withdrawal(users, monkeypatch, kind):
    _, author, editor = users
    monkeypatch.setattr(scheduling, "date_now", lambda: datetime(2027, 1, 1, 12))
    pid = call(editor, "project.create", title="示例项目", status="active")["id"]
    checklist = "任务,负责人,开始,阶段,类型\n评审,甲,2027-03-01,筹备," + kind
    source = submit(author, prepare(author, "清单.csv", checklist.encode()), license="允许团队复用")["id"]
    extracted = call(editor, "project.extract", project_id=pid, document=source)

    def apply(tasks, **origin):
        args = dict(project_id=pid, tasks=tasks, **origin)
        plan = call(editor, "project.plan", **args)
        return call(editor, "project.apply", **args, revision=plan["revision"],
                    fingerprint=plan["fingerprint"], selected=[1], confirm=True)

    apply(extracted["tasks"], document=source, source_sha=extracted["source_sha"])
    original = call(editor, "project.get", id=pid)["items"][0]
    call(author, "kb.withdraw", id=source, confirm=True)
    with pytest.raises(C.Problem):
        call(editor, "kb.read", id=source)
    with pytest.raises(C.Problem):
        call(editor, "project.item.add", project_id=pid, title="新事项", start="2027-03-01",
             kind=kind, source=source, status="cancelled")
    fields = {k: original[k] for k in ("id", "revision", "kind", "title", "person", "start",
                                       "end", "hours", "url", "note", "source")}
    for change in (dict(note="改备注"), dict(title="改标题"), dict(source="kd_missing")):
        with pytest.raises(C.Problem):
            call(editor, "project.item.update", **dict(fields, **change), status="cancelled")
    assert call(editor, "project.get", id=pid)["items"] == [original]

    # This fresh cancellation is based on the project item, not the withdrawn document.
    apply([dict(extracted["tasks"][0], item=original["id"], operation="cancel")])
    after = call(editor, "project.get", id=pid)["items"][0]
    assert after["status"] == "cancelled" and after["source"] == source
    assert after["revision"] == original["revision"] + 1
    assert all(after[k] == fields[k] for k in fields if k != "revision")
    assert not call(editor, "project.calendar", project_id=pid)["items"]
    with pytest.raises(C.Problem):
        call(editor, "project.item.update", **dict(fields, revision=after["revision"]), status="planned")
