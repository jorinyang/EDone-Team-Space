import json
import zipfile

import pytest

from handbook.check_guide import check, check_cues, check_links


def test_invalid_chapter_reference_is_rejected():
    data = [{"id": "example", "steps": [{"ref": "01.1"}]}]
    guide = [{"n": "01", "map": "example", "steps": [{}]}]
    assert check_links(guide, data) == 1
    for cue in ("00.1", "01.0", "01.2", "02.1", "1.1", "01.1#other"):
        data[0]["steps"][0]["ref"] = cue
        with pytest.raises(ValueError, match="Unknown video step"):
            check_links(guide, data)


def test_subtitles_must_match_their_steps():
    data = {"n": "01", "duration": 3.0, "steps": [
        {"k": "01-01", "label": "查找", "say": "选择标题", "start": 0, "duration": 3.0}
    ]}
    vtt = "WEBVTT\n\n00:00:00.100 --> 00:00:02.950\n选择标题\n"
    check_cues(data, vtt)
    for wrong in (vtt.replace("标题", "内容"), vtt.replace("02.950", "03.500")):
        with pytest.raises(ValueError):
            check_cues(data, wrong)


def sample(root):
    def const(name, value):
        return f"const {name} = {json.dumps(value)};\n"

    routes = [{"id": "example", "steps": [{"ref": "01.1"}]}]
    chapter = {"n": "01", "map": "example", "label": "One", "id": "01-example",
               "duration": 3.0, "steps": [
                   {"k": "01-01", "label": "Start", "say": "Ready", "start": 0, "duration": 3.0}
               ]}
    files = {
        "chapters.js": const("CHAPTERS", [chapter]),
        "guide.js": const("groups", [["Home", "01"]]) + const("labels", ["One"]) +
                    const("maps", {"1": "example"}),
        "index.html": '<a href="#ch=01&amp;step=1">One</a>',
        "flows.html": const("ROUTES", routes) + const("PAIRED", True) + const("WORKSPACE", False),
        "guide.css": "body{}",
        "media/01-example.vtt": "WEBVTT\n\n00:00:00.100 --> 00:00:02.950\nReady\n",
        "media/01-example.mp4": "dummy-video",
        "media/01-example.webp": "dummy-cover",
    }
    (root / "media").mkdir(parents=True)
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf8")
    return files, routes


def test_guide_package_and_source_consistency(tmp_path):
    root = tmp_path / "manual"
    files, routes = sample(root)
    source = tmp_path / "routes.json"
    source.write_text(json.dumps(routes), encoding="utf8")
    package = tmp_path / "manual.zip"
    with zipfile.ZipFile(package, "w") as z:
        for name in files:
            z.write(root / name, name)
    assert check(root, source, package) == {
        "chapters": 1, "steps": 1, "routes": 1, "links": 1, "files": 8, "archive_checked": True,
    }
    source.write_text("[]", encoding="utf8")
    with pytest.raises(ValueError, match="Obsolete diagrams"):
        check(root, source)
    (root / "index.html").write_text('<a href="#ch=01&step=2">Two</a>', encoding="utf8")
    with pytest.raises(ValueError, match="Broken shortcut"):
        check(root)


@pytest.mark.parametrize("invalid", ["content", "path", "link"])
def test_guide_archive_rejects_unexpected_data(tmp_path, invalid):
    root = tmp_path / "manual"
    files, _ = sample(root)
    package = tmp_path / "manual.zip"
    with zipfile.ZipFile(package, "w") as z:
        for name in files:
            if name != "guide.css":
                z.write(root / name, name)
            elif invalid == "link":
                entry = zipfile.ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = 0o120777 << 16
                z.writestr(entry, b"body{}")
            elif invalid == "path":
                z.writestr("../guide.css", b"body{}")
            else:
                z.writestr(name, b"page{}")
    with pytest.raises(ValueError, match="ZIP"):
        check(root, archive=package)
