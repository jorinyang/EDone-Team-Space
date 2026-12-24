"""Evidence checks for the synthetic handoff lab. No tool, file or model access."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json

from bridge import edone_history as history


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


class Blocked(ValueError):
    """The example must stop before the next side effect."""


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


# order, quantity, signed quantity, promised (ISO), last receipt (ISO)
ORDERS = [
    ["MX-01", 10, 10, "2026-12-10", "2026-12-10"],
    ["MX-02", 8, 3, "2026-12-10", "2026-12-09"],
    ["MX-03", 6, 6, "2026-12-10", "2026-12-12"],
    ["MX-04", 5, 0, "2026-12-11", None],
]
REQUEST = "为四笔订单写交付改善方案和可筛选的演示，先按发货日看。"
CORRECTION = "纠正一下，发货不代表签收。按足量签收日判断，部分签收和无凭证都列待核。"
DECISION = "签足且不晚于承诺日才算按期，签足但晚于承诺日算逾期。"
FAILURE = "曾按首批发货统计，拆单时会把尚未签足的订单误报为完成。"
# A long visible answer exercises local excerpting. No log or hidden reasoning.
REPLIES = ("初稿按发货单核对。" + "需要按批次复查交付记录。" * 550, "已改用签收凭证，逐单核对数量。")
ROLES = ("Claude Code", "Codex")
CRITICAL = {"user", "correction", "decision", "failure", "constraint", "next"}


def selected_history(replies=REPLIES):
    """Two deliberately selected visible turns and explicit annotations."""
    first, _ = history.import_visible([
        {"role": "user", "content": REQUEST},
        {"role": "assistant", "content": replies[0]},
    ])
    second, _ = history.import_visible([
        {"role": "user", "content": CORRECTION},
        {"role": "assistant", "content": replies[1]},
        {"kind": "decision", "text": DECISION},
        {"kind": "failure", "text": FAILURE},
        {"kind": "constraint", "text": encode(ORDERS)},
        {"kind": "next", "text": "核对方案和样例，等待负责人验收。"},
    ], corrections=[1])
    return first, second


def basis(events, source, documents, material):
    """A versioned, ordered list of facts one must see in this specific scenario."""
    pins = [
        dict(seq=i, kind=e["kind"], sha=digest(e["text"]))
        for i, e in enumerate(events, 1) if e["kind"] in CRITICAL
    ]
    require({p["kind"] for p in pins} == CRITICAL, "missing required event")
    return dict(source=source, material=material, pins=pins, knowledge=[
        dict(id=d["id"], part=d["part"], sha=digest(d["content"])) for d in documents
    ])


def projection(text, delivery, expected):
    """Verify the actual local projection, including every required text after compaction."""
    require(digest(text) == delivery["sha256"], "projection changed")
    require(len(text.encode()) == delivery["window"]["bytes_after"] <= delivery["window"]["available_bytes"],
            "outside window")
    items = [json.loads(line) for line in text.split("\n") if line.startswith("{")]
    by_id = {v["src"]: v for v in items}
    require(len(by_id) == len(items) == 2, "unexpected context")
    for key in ("source", "material"):
        match = expected[key]
        row = by_id.get(match["id"])
        require(row and (row["version"], row["sha"]) == (match["version"], match["sha"])
                and row.get("source_version", row["version"]) == row["version"], "stale version")
    session = by_id[expected["source"]["id"]]
    events = session.get("events") if session.get("local_excerpt") else history.parse(session["body"])
    require(events, "no transcript")
    raw = by_id[expected["material"]["id"]]["body"]
    require(digest(raw) == expected["material"]["sha"], "knowledge excerpt incomplete")
    documents = json.loads(raw)
    actual = basis(events, expected["source"], documents, expected["material"])
    require(actual == expected, "required evidence missing or shortened")
    return dict(events=events, knowledge=documents, evidence=actual)


def produce(role, packet):
    """Two deterministic workers, not a claim about model quality."""
    require(role in ROLES, "unassigned worker")
    facts = {e["kind"]: e["text"] for e in packet["events"]}
    require(facts["correction"] == CORRECTION and facts["decision"] == DECISION, "unknown policy")
    rows = []
    for order, ordered, signed, promised, receipt in json.loads(facts["constraint"]):
        status = "待核" if signed < ordered or not receipt else "逾期" if receipt > promised else "按期"
        rows.append(dict(order=order, ordered=ordered, signed=signed, promised=promised,
                         receipt=receipt, status=status))
    if role == ROLES[0]:
        totals = Counter(row["status"] for row in rows)
        content = dict(
            summary=dict(totals), follow_up=[row["order"] for row in rows if row["status"] == "待核"],
            proposal=["仓库逐批登记签收数量与凭证。", "项目负责人复核缺口并向客户确认补签日期。",
                      "每周将逾期复盘与待核清单分开，保留更正记录。"],
        )
    else:
        content = dict(rows=rows, filters=["全部", "按期", "逾期", "待核"])
    return dict(role=role, citations=packet["evidence"], content=content)


def submitted(role, receipt, output):
    """Associate each submission with its own delivery before combining the two."""
    require(output.get("role") == receipt["role"] == role, "wrong submitting role")
    receipt["submitted_sha"] = digest(encode(output))
    return output


def verify(outputs, expected):
    """Independent fixed oracle for this fixture. Does not reuse the worker's algorithm."""
    require(tuple(o["role"] for o in outputs) == ROLES, "missing or duplicate role, or wrong order")
    require(all(o["citations"] == expected for o in outputs), "citation mismatch")
    work = {o["role"]: o["content"] for o in outputs}
    plan, dashboard = (work[r] for r in ROLES)
    require(plan["summary"] == {"按期": 1, "逾期": 1, "待核": 2} and plan["follow_up"] == ["MX-02", "MX-04"]
            and plan["proposal"], "proposal mismatch")
    require([[r[k] for k in ("order", "ordered", "signed", "promised", "receipt")]
             for r in dashboard["rows"]] == ORDERS, "changed order data")
    require([r["status"] for r in dashboard["rows"]] == ["按期", "待核", "逾期", "待核"]
            and set(dashboard["filters"]) == {"全部", "按期", "逾期", "待核"}, "dashboard mismatch")
    return digest(encode(outputs))
