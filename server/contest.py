"""Evidence-based AI competition handoffs and deterministic rehearsal tools."""
from collections import Counter
from datetime import datetime, timedelta, date
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal

from pydantic import Field

from .core import Model, require, tool
from .suite_catalog import GUIDES

Label = Annotated[str, Field(min_length=1, max_length=80)]
Version = Annotated[str, Field(min_length=1, max_length=50)]
Evidence = Annotated[str, Field(max_length=350)]
Minute = Annotated[int, Field(ge=0, le=240)]
Stage = Literal["launch", "work", "roadshow", "publicity", "event", "followup"]

# A stage may reuse approved deliverables. Changes invalidate downstream evidence,
# never the source itself. The initial rule card and final results are distinct.
INPUTS = {
    "launch": ("plan", "rules"),
    "work": ("portfolio", "workflow", "rules"),
    "roadshow": ("evidence", "rules", "storyboard"),
    "publicity": ("evidence", "copy"),
    "event": ("rules", "event", "evidence", "finals"),
    "followup": ("report", "retrospective"),
}
DEPENDS = {"storyboard": ("evidence", "rules"), "copy": ("evidence",),
           "finals": ("rules", "event", "evidence"), "workflow": ("portfolio",),
           "retrospective": ("report",)}
TITLES = {g["id"]: g["title"] for g in GUIDES["contest"]}


class Deliverable(Model):
    task: Label
    version: Version
    owner: Label
    evidence: Evidence = ""
    confirmed: bool = False
    based_on: Annotated[dict[Label, Version], Field(max_length=10)] = Field(default_factory=dict)


@tool("contest.handoff", "核对阶段交接。stage 可选 launch 启动、work 作品、roadshow 路演、publicity 宣传、event 赛事、followup 复盘。先空查必需项，再传版本与上游依据。", loop=True)
def handoff(c, stage: Stage, items: Annotated[list[Deliverable], Field(max_length=30)] | None = None):
    selected = INPUTS[stage]
    by_task = {}
    for item in items or []:
        require(item.task in selected and item.task not in by_task, "请为本阶段每项交付物提供一个当前版本", 422)
        require(set(item.based_on) <= set(DEPENDS.get(item.task, ())), "该交付物引用了不适用的上游任务", 422)
        by_task[item.task] = item
    checks = []
    for task in selected:
        item = by_task.get(task)
        need = DEPENDS.get(task, ())
        problems = []
        if not item:
            problems.append("缺少交付物")
        else:
            if not item.evidence:
                problems.append("缺少证据位置")
            if not item.confirmed:
                problems.append("负责人未确认")
            for parent in need:
                if parent not in by_task or item.based_on.get(parent) != by_task[parent].version:
                    problems.append("请核对上游版本 · " + TITLES[parent])
                elif not by_task[parent].confirmed or not by_task[parent].evidence:
                    problems.append("上游材料待核验 · " + TITLES[parent])
        checks.append(dict(task=task, title=TITLES[task], based_on=list(need),
                           version=item.version if item else None, owner=item.owner if item else None,
                           issues=problems, ready=not problems))
    return dict(stage=stage, ready=all(r["ready"] for r in checks), items=checks,
                notice="只检查提交的确认状态、版本关系和证据字段，不代替原件验收。")


class Progress(Model):
    entrant: Label
    scene: Label
    revision: Annotated[int, Field(ge=1)]
    status: Literal["planned", "active", "blocked", "done"]
    due: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    owner: Label
    evidence: Evidence = ""


@tool("contest.board", "按选手、场景、修订号整理陪跑台账。as_of 和 due 用 YYYY-MM-DD，识别重复、阻塞、逾期、缺少证据的完成项。", loop=True)
def board(c, as_of: str, entries: Annotated[list[Progress], Field(min_length=1, max_length=500)]):
    current = {}
    versions = {}
    try:
        today = date.fromisoformat(as_of)
        require(today.isoformat() == as_of, "请使用 YYYY-MM-DD 日期", 422)
        for row in entries:
            date.fromisoformat(row.due)
            key = (row.entrant, row.scene)
            old = versions.get((*key, row.revision))
            require(old is None or old == row, "同一选手、场景和修订号存在冲突，请核对台账", 422)
            versions[(*key, row.revision)] = row
            if key not in current or current[key].revision < row.revision:
                current[key] = row
    except ValueError:
        require(False, "请使用有效日期", 422)
    counts = Counter()
    items = []
    for row in current.values():
        status = "missing" if row.status == "done" and not row.evidence else row.status
        late = status != "done" and row.due < as_of
        counts[status] += 1
        items.append(dict(**row.model_dump(), checked_status=status, overdue=late))
    return dict(items=items, entrants=len({x.entrant for x in current.values()}), total=len(items),
                superseded=len(entries) - len(items), counts=dict(counts),
                overdue=sum(item["overdue"] for item in items))


class Ballot(Model):
    judge: Label
    scores: Annotated[dict[Label, Annotated[float, Field(ge=0, le=10000)]], Field(max_length=25)] = Field(default_factory=dict)
    recused: bool = False


class Entry(Model):
    work: Label
    ballots: Annotated[list[Ballot], Field(min_length=1, max_length=60)]


@tool("contest.score", "按指定规则版本和百分比权重试算评分。逐票核对维度与量程，剔除回避票，有效票不足暂停排名，同分并列供复核。", loop=True)
def score(c, rule_version: Version,
          weights: Annotated[dict[Label, Annotated[float, Field(gt=0, le=100)]], Field(min_length=1, max_length=25)],
          maximum: Annotated[float, Field(gt=0, le=10000)],
          quorum: Annotated[int, Field(ge=1, le=60)],
          entries: Annotated[list[Entry], Field(min_length=1, max_length=150)]):
    scale = Decimal(str(maximum))
    amounts = {k: Decimal(str(w)) for k, w in weights.items()}
    require(sum(amounts.values()) == 100, "各维度权重之和应为 100", 422)
    require(len({e.work for e in entries}) == len(entries), "作品编号重复", 422)
    items = []
    for entry in entries:
        totals = {k: Decimal(0) for k in amounts}
        judges = set()
        count = 0
        for ballot in entry.ballots:
            require(ballot.judge not in judges, "同一评委对同一作品不能重复投票", 422)
            judges.add(ballot.judge)
            if ballot.recused:
                require(not ballot.scores, "回避票不能附带分数", 422)
                continue
            require(set(ballot.scores) == set(amounts), "评分维度与规则不符，缺分不能补零", 422)
            for k, value in ballot.scores.items():
                require(value <= maximum, "分数超出规则量程", 422)
                totals[k] += Decimal(str(value))
            count += 1
        points = None
        averages = {}
        if count >= quorum:
            total = sum(totals[k] * weight for k, weight in amounts.items()) / scale / count
            points = float(total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
            averages = {k: float(v / count) for k, v in totals.items()}
        items.append(dict(work=entry.work, valid=count, recused=len(judges) - count, missing=max(0, quorum - count),
                          averages=averages, score=points, rank=None, tie=False))
    ready = all(row["score"] is not None for row in items)
    if ready:
        items.sort(key=lambda x: -x["score"])
        occurrences = Counter(r["score"] for r in items)
        for idx, row in enumerate(items):
            row["tie"] = occurrences[row["score"]] > 1
            row["rank"] = items[idx - 1]["rank"] if idx and row["score"] == items[idx - 1]["score"] else idx + 1
    return dict(rule_version=rule_version, ready=ready, items=items, review_ties=any(r["tie"] for r in items),
                method="各维度取有效票均分，按量程折成百分制加权。总分四舍五入保留两位，同分并列，结果仅供复核。")


@tool("contest.runsheet", "按出场编号和开始时刻排决赛流程，分别列出讲解、演示、答辩、计分和换场的起止时刻。单位为分钟。", loop=True)
def runsheet(c, start: Annotated[str, Field(pattern=r"^\d{2}:\d{2}$")],
             works: Annotated[list[Label], Field(min_length=1, max_length=150)],
             talk: Minute, demo: Minute, questions: Minute, scoring: Minute, transition: Minute):
    require(len(set(works)) == len(works), "作品出场编号重复", 422)
    require(talk + demo > 0, "讲解和演示不能同时为零", 422)
    try:
        cursor = datetime.strptime(start, "%H:%M")
    except ValueError:
        require(False, "请使用有效的 24 小时时刻", 422)
    origin = cursor
    items = []
    for index, work in enumerate(works):
        segments = []
        for title, minutes in (("讲解", talk), ("演示", demo), ("答辩", questions), ("计分", scoring),
                               ("换场", transition if index + 1 < len(works) else 0)):
            if not minutes:
                continue
            stop = cursor + timedelta(minutes=minutes)
            require(stop.date() == origin.date(), "排期跨日，请分场次安排", 422)
            segments.append(dict(title=title, start=cursor.strftime("%H:%M"), end=stop.strftime("%H:%M")))
            cursor = stop
        items.append(dict(work=work, segments=segments))
    return dict(items=items, end=cursor.strftime("%H:%M"), minutes=(cursor - origin).seconds // 60)
