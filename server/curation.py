"""Reviewed skill sources. No network access or execution during discovery.

A deployment opts in with an immutable, administrator-owned catalog directory.
Only allowlisted evidence IDs survive refreshes of the knowledge index. A
partial installation must not silently republish the old evidence directory.
"""
from functools import lru_cache
from pathlib import Path
import json
import logging
import re
from zipfile import BadZipFile

from . import skillpack
from .core import Problem, require

SOURCES = (
    {
        "repo": "jorinyang/ai-structured-thinking",
        "commit": "b8e690b3209c5afb75bed39f7de23f67e1b7df59",
        "digest": "959416eb915894578caf56cf5e79361fbfb1cb6c5cbe4847e9633aa4866f14e9",
        "intro": "把零散想法、会议听记或纪要拆成六个维度，提炼结构，生成可用于配图的说明。",
        "example": "把这份已脱敏的访谈纪要整理成一页结构图，标出还需核实的问题。",
    },
    {
        "repo": "alchaincyf/nuwa-skill",
        "commit": "855bb9dae7b23c11fc2ccbfe616ec0ca78c06efa",
        "digest": "a9e3ce5000445af0ec3e803e5f2fc95b227dc9c5c5993b4b188914ea0ac721ec",
        "intro": "女娲 · 从公开资料中提炼人物的工作方法，生成带场景和示例的技能。调用名为 huashu-nuwa。",
        "example": "根据这批获准使用的访谈资料提炼一份产品决策方法，列出依据与适用边界。",
    },
    {
        "repo": "alchaincyf/darwin-skill",
        "commit": "e6f02b9f08ca3326d224bacf1c7392e0ab9625d4",
        "digest": "ad7566915bf676afabec90730f76c26378317963f61416ddaef17c01efd359dd",
        "intro": "达尔文 · 评估已有 SKILL.md，找出触发和执行中的缺口，用对照样例验证改写效果。",
        "example": "检查这份周报技能为什么会漏掉待办，给出改动建议和可复测的输入样例。",
    },
)


def source_info(source):
    return {
        "title": source["repo"].split("/")[1],
        "url": f"https://github.com/{source['repo']}/tree/{source['commit']}",
        "intro": source["intro"],
        "example": source["example"],
        "license": "MIT",
        "commit": source["commit"],
    }


def load(directory: Path):
    """Validate once per release. Archive contents are checked again on download."""
    if not directory.exists():
        return None, ()
    return _installed(directory, _selection(directory))


def _selection(directory):
    try:
        return (directory / "selection.json").read_text(encoding="utf-8")
    except (OSError, ValueError):
        raise Problem(503, "共享库更新未完成，已暂停读取") from None


@lru_cache(maxsize=4)
def _installed(directory, raw_selection):
    try:
        policy = json.loads(raw_selection)
        keep = policy["keep"]
        require(policy["schema"] == 1 and isinstance(keep, list) and
                all(isinstance(k, str) and re.fullmatch("[a-f0-9]{24}", k) for k in keep),
                "共享库清单无效", 503)
        records = []
        for source in SOURCES:
            key = source["digest"][:24]
            path = directory / (key + ".zip")
            raw = path.read_bytes()
            meta = skillpack.manifest(skillpack.read_package(raw, path.name))
            require(meta["digest"] == source["digest"], "技能包版本与清单不符", 503)
            records.append(dict(meta=meta, owner=None, author=source["repo"].split("/")[0],
                                status="published", sources=[], normalized="", created=0,
                                imported=True, bundle=source_info(source), archive=path))
        return frozenset(keep), tuple(records)
    except Problem:
        raise
    except (OSError, ValueError, TypeError, KeyError, BadZipFile, skillpack.yaml.YAMLError):
        logging.getLogger("edone").exception("Cannot load the managed skill catalog")
        raise Problem(503, "共享库更新未完成，已暂停读取") from None


def reserved(bundles, meta):
    names = {x.casefold() for r in bundles for x in (r["meta"]["name"], r["bundle"]["title"])}
    display = meta["frontmatter"].get("x-edone-original-name")
    return any(str(name).strip().casefold() in names for name in (meta["name"], display))


def aliases(directory: Path):
    """Tenant-specific routing names stay in the local deployment, off the public repository."""
    if not directory.exists():
        return {}
    selection = _selection(directory)
    _installed(directory, selection)
    return _aliases(selection)


@lru_cache(maxsize=4)
def _aliases(selection):
    try:
        raw = json.loads(selection)
        names = raw.get("aliases", {})
        require(isinstance(names, dict) and all(
            isinstance(items, list) and all(isinstance(x, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", x) for x in items)
            for items in names.values()), "任务别名格式错误", 503)
        return names
    except (OSError, ValueError):
        raise Problem(503, "任务目录未准备好") from None
