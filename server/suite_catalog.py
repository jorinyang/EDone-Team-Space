"""Two scoped MCP servers, sharing EDone's transport, authorization and audit."""
import json
from typing import Annotated

from pydantic import Field

from . import curation, auth
from .core import BASE, ROOT, TOOLS, Limit, Offset, Query, found, require, tool

SUITES = {
    "contest": {
        "title": "标准 AI 大赛运营套件",
        "description": "从客户需求到赛事复盘，串联报名、陪跑、作品证据、路演、传播与评审。可核查交接、排决赛日程、试算评分。",
        "example": "帮我准备决赛路演，从现有作品包里找出缺的证据，再按这次赛制排一份时间表。",
        "start": "program",
    },
    "catering": {
        "title": "标准餐饮行业技能包",
        "description": "覆盖门店经营、店长辅导、产品与菜单、品牌增长和供应链。可核对排班、菜单收益、订货、报价和成本。",
        "example": "帮我做这周的门店补货计划，先核对可用库存，再按预测销量和包装规格试算订货量。",
        "start": "ordering",
    },
}
PATHS = {"/mcp/" + key: key for key in SUITES}
GUIDES = {key: json.loads((BASE / (key + "_guides.json")).read_text(encoding="utf-8")) for key in SUITES}
ENDPOINTS = {"https://" + auth.HOSTS["mcp"] + path for path in PATHS}
NOTICE = "仅处理本次提供的数据，不读取团队原件，不发送通知、下单或发布结果。请核实数据并由负责人确认。"


def instructions(key):
    return (f"先用 {key}.catalog 按业务问题检索，再用 {key}.guide 取得所需输入、操作方法与交付检查。"
            "优先使用已确认事实，缺项逐一补齐，禁止编造证据。计算工具只做试算。" + NOTICE)


def matches(guide, terms, aliases):
    text = " ".join([guide["id"], guide["group"], guide["title"], *aliases,
                     *guide["inputs"], *guide["steps"], *guide["outputs"]]).casefold()
    return all(t in text for t in terms)


def listing(key, q, group="", limit=60, offset=0):
    aliases = curation.aliases(ROOT / "ability-library-v1")
    terms = q.casefold().split()
    records = []
    for g in GUIDES[key]:
        if group and group != g["group"]:
            continue
        if matches(g, terms, aliases.get(key + "." + g["id"], [])):
            records.append({k: g[k] for k in ("id", "title", "group")})
    return dict(items=records[offset:offset + limit], total=len(records),
                groups=list(dict.fromkeys(g["group"] for g in GUIDES[key])),
                next=offset + limit if offset + limit < len(records) else None)


def endpoint(key, *, detail=False):
    info = SUITES[key]
    url = "https://" + auth.HOSTS["mcp"] + "/mcp/" + key
    names = [n for n in TOOLS if n.startswith(key + ".")]
    row = dict(id="edone-" + key, suite=key, title=info["title"], description=info["description"],
               author="EDone Team Space", mine=False, updated=0, builtin=True,
               count=len(GUIDES[key]), tools=len(names), example=info["example"])
    if detail:
        row.update(endpoint=url, start=info["start"], instructions=instructions(key),
                   config={"mcpServers": {row["id"]: {"url": url}}},
                   methods=[dict(name=n, description=TOOLS[n].description) for n in sorted(names)])
    return row


def directory(q):
    items = []
    for key in SUITES:
        row = endpoint(key)
        introduction = " ".join((key, row["title"], row["description"], "MCP", row["author"])).casefold()
        if all(t in introduction for t in q.casefold().split()) or listing(key, q)["total"]:
            items.append(row)
    return items


@tool("contest.catalog", "搜索 AI 大赛筹备、作品、路演、宣传、赛事、复盘任务，返回可交给 contest.guide 的编号。", loop=True)
def contest_catalog(c, q: Query = "", group: Query = "", limit: Limit = 60, offset: Offset = 0):
    return listing("contest", q, group, limit, offset)


@tool("catering.catalog", "搜索餐饮门店、店长、菜单、品牌与供应链任务，返回可交给 catering.guide 的编号。", loop=True)
def catering_catalog(c, q: Query = "", group: Query = "", limit: Limit = 60, offset: Offset = 0):
    return listing("catering", q, group, limit, offset)


TaskId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$", description="目录中的 id 或原技能名")]
Text = Annotated[str, Field(max_length=1600)]
Facts = Annotated[dict[Annotated[str, Field(max_length=80)], Text], Field(max_length=20)]


def guide(key, task, facts):
    aliases = curation.aliases(ROOT / "ability-library-v1")
    item = found(next((g for g in GUIDES[key] if g["id"] == task or
                       task in aliases.get(key + "." + g["id"], [])), None))
    values = facts or {}
    unknown = set(values) - set(item["inputs"])
    require(not unknown, "请按以下输入项提供 facts · " + "、".join(item["inputs"]), 422)
    missing = [k for k in item["inputs"] if not values.get(k, "").strip()]
    template = {k: values.get(k) or "" for k in item["inputs"]}
    rows = ["# " + item["title"], "", "## 输入"]
    rows.extend(f"- {k}　{v or '待补'}" for k, v in template.items())
    rows.extend(["", "## 操作", *("- " + x for x in item["steps"]), "", "## 交付检查"])
    rows.extend("- [ ] " + x for x in item["outputs"])
    rows.extend(["", item["check"]])
    return dict(**item, facts=template, missing=missing, ready=not missing,
                worksheet="\n".join(rows), notice=NOTICE)


@tool("contest.guide", "按任务编号取得大赛任务工作单。可先只传 task，再按返回的 inputs 填写 facts，核对缺件和交付条件。", loop=True)
def contest_guide(c, task: TaskId, facts: Facts | None = None):
    return guide("contest", task, facts)


@tool("catering.guide", "按任务编号取得餐饮经营工作单。可先只传 task，再用 inputs 中的中文字段填写 facts，核对缺项和执行条件。", loop=True)
def catering_guide(c, task: TaskId, facts: Facts | None = None):
    return guide("catering", task, facts)
