"""Verify handbook chapters, captions, destinations and (optionally) the offline ZIP.

No JavaScript from the handbook is executed. Run with Python 3.10 or newer.
"""
import argparse
import hashlib
import json
import math
import re
import zipfile
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def as_time(value):
    m = re.fullmatch(r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9])\.([0-9]{3})", value)
    require(m, "Invalid WebVTT timestamp")
    h, minutes, sec, millis = map(int, m.groups())
    return 3600 * h + 60 * minutes + sec + millis / 1000


def check_cues(chapter, subtitles):
    n = chapter["n"]
    steps = chapter["steps"]
    head, *blocks = re.split(r"\n[ \t]*\n", subtitles.replace("\r\n", "\n").strip())
    require(head == "WEBVTT" and len(blocks) == len(steps) > 0, f"{n} cue count")
    elapsed = 0.0
    previous = 0.0
    for i, (s, block) in enumerate(zip(steps, blocks), 1):
        key = f"{n}-{i:02d}"
        require(s["k"] == key and s["label"].strip() and s["say"].strip(), f"{key} step metadata")
        start, duration = s["start"], s["duration"]
        require(math.isfinite(duration) and duration > 0 and start >= 0 and
                abs(start - elapsed) <= 0.02, f"{key} noncontinuous steps")
        elapsed = start + duration
        timing, *text = block.splitlines()
        begin, end = map(as_time, timing.split(" --> "))
        require(previous <= begin < end and start - 0.02 <= begin and
                end <= elapsed + 0.02, f"{key} caption outside step")
        require("".join(text).strip() == s["say"].strip(), f"{key} caption mismatch")
        previous = end
    require(abs(elapsed - chapter["duration"]) <= 0.02, f"{n} chapter duration")


def check_links(chapters, routes):
    by_id = {c["n"]: c for c in chapters}
    require(len(by_id) == len(chapters) > 0, "Duplicate or missing chapter")
    keys = {r["id"] for r in routes}
    require(len(keys) == len(routes) > 0, "Duplicate or missing route")
    for c in chapters:
        require(c["map"] in keys, f"Unknown diagram for {c['n']}")
    links = 0
    for route in routes:
        require(route["steps"], f"Empty diagram {route['id']}")
        for s in route["steps"]:
            m = re.fullmatch(r"(0[1-9]|[1-9][0-9])\.([1-9][0-9]*)", s.get("ref", ""))
            require(m and m[1] in by_id and int(m[2]) <= len(by_id[m[1]]["steps"]),
                    f"Unknown video step in {route['id']} ({s.get('ref')})")
            links += 1
    return links


def read_assignment(source, name):
    match = re.search(r"(?:^|\n)const " + re.escape(name) + r"\s*=\s*", source)
    require(match, "Missing " + name)
    return json.JSONDecoder().raw_decode(source, match.end())[0]


def file_hash(stream):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.digest()


def check(root, routes_file=None, archive=None):
    def read(path):
        return (root / path).read_text(encoding="utf-8-sig")

    require(root.is_dir() and not root.is_symlink() and
            not any(p.is_symlink() for p in root.rglob("*")), "Missing manual or link in manual")
    chapters = read_assignment(read("chapters.js"), "CHAPTERS")
    player = read("guide.js")
    menu = read_assignment(player, "groups")
    order = [n for _, group in menu for n in group.split()]
    labels = read_assignment(player, "labels")
    maps = read_assignment(player, "maps")
    require(sorted(order) == sorted(c["n"] for c in chapters), "Menu coverage")
    flow = read("flows.html")
    routes = read_assignment(flow, "ROUTES")
    require(read_assignment(flow, "PAIRED") is True and read_assignment(flow, "WORKSPACE") is False,
            "Expected a paired offline diagram")
    if routes_file:
        require(routes == json.loads(routes_file.read_text(encoding="utf-8-sig")), "Obsolete diagrams")
    links = check_links(chapters, routes)
    names = {"index.html", "chapters.js", "guide.css", "guide.js", "flows.html"}
    for c in chapters:
        n = c["n"]
        require(re.fullmatch(r"(?:0[1-9]|[1-9][0-9])", n) and
                re.fullmatch(n + r"-[a-z0-9-]{1,46}", c["id"]), "Unexpected asset name")
        require(int(n) <= len(labels) and labels[int(n) - 1] == c["label"] and
                maps.get(str(int(n))) == c["map"], f"{n} chapter navigation")
        file = "media/" + c["id"]
        for ext in (".mp4", ".webp", ".vtt"):
            names.add(file + ext)
            path = root / (file + ext)
            require(path.is_file() and not path.is_symlink() and path.stat().st_size > 0,
                    f"{n} missing {ext}")
        check_cues(c, read(file + ".vtt"))
    require({p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
            - {"EDone-Guide.zip"} == names, "Unexpected or missing file")
    chapter_sizes = {c["n"]: len(c["steps"]) for c in chapters}
    for fragment in re.findall(r'href="#ch=([^"]+)"', read("index.html")):
        m = re.fullmatch(r"([0-9]{2})(?:&(?:amp;)?step=([1-9][0-9]*))?", fragment)
        require(m and 1 <= int(m[2] or "1") <= chapter_sizes.get(m[1], 0), "Broken shortcut")
    if archive:
        require(archive.is_file() and not archive.is_symlink(), "Expected a regular ZIP")
        with zipfile.ZipFile(archive) as z:
            require(len(z.namelist()) == len(names) and set(z.namelist()) == names, "ZIP file list")
            for name in names:
                entry = z.getinfo(name)
                require(entry.file_size == (root / name).stat().st_size and
                        (entry.external_attr >> 16) & 0o170000 in (0, 0o100000), "ZIP entry")
                with z.open(entry) as packed, (root / name).open("rb") as source:
                    require(file_hash(packed) == file_hash(source), "ZIP content mismatch")
    return {"chapters": len(chapters), "steps": sum(chapter_sizes.values()), "routes": len(routes),
            "links": links, "files": len(names), "archive_checked": bool(archive)}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--routes", type=Path)
    cli.add_argument("--archive", type=Path)
    options = cli.parse_args()
    print(json.dumps(check(options.root, options.routes, options.archive)))
