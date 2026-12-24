"""Pinned Chinese introductions. Repository text is never loaded or run at runtime."""
import json

from .core import BASE, Identifier, Limit, Offset, Query, found, tool

PROJECTS = json.loads((BASE / "library_projects.json").read_text(encoding="utf-8"))
CATEGORIES = list(dict.fromkeys(row["category"] for row in PROJECTS))
STARS = json.loads((BASE / "library_stars.json").read_text(encoding="utf-8"))
for row in PROJECTS:
    row["stars"] = STARS["stars"][row["repo"]]
PROJECTS.sort(key=lambda row: (-row["stars"], row["repo"].casefold()))


@tool("oss.list", "按名称、用途、仓库或分类搜索开源项目，按 GitHub Star 数从高到低返回，附统计日期。", loop=True)
def projects(c, q: Query = "", category: Query = "", limit: Limit = 24, offset: Offset = 0):
    items = []
    terms = q.casefold().split()
    for row in PROJECTS:
        if category and row["category"] != category:
            continue
        text = " ".join([row[k] for k in ("name", "category", "repo", "topic", "summary", "audience", "example")]
                        + row["features"] + row.get("aliases", [])).casefold()
        if all(t in text for t in terms):
            items.append({k: row[k] for k in ("id", "name", "category", "repo", "topic", "summary", "url", "stars")})
    return dict(items=items[offset:offset + limit], total=len(items), categories=CATEGORIES, stars_as_of=STARS["as_of"])


@tool("oss.get", "读取开源项目的 GitHub Star 数、中文功能说明、试用场景、使用边界、README 配图及原文链接。", loop=True)
def project(c, id: Identifier):
    row = found(next((row for row in PROJECTS if row["id"] == id), None))
    return dict(row, stars_as_of=STARS["as_of"])
