"""Stage an immutable, opt-in ability library using reviewed local files only."""
from pathlib import Path
import argparse
import json
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import curation, skillpack, suite_catalog


def verify(folder):
    keep, records = curation.load(folder)
    if keep is None or len(records) != len(curation.SOURCES):
        raise ValueError("Incomplete managed library")
    known = {suite + "." + g["id"] for suite, guides in suite_catalog.GUIDES.items() for g in guides}
    seen = set()
    for key, names in curation.aliases(folder).items():
        if key not in known:
            raise ValueError("Unknown guide")
        for name in names:
            target = key.split(".")[0] + "." + name
            if not name or target in seen or target in known:
                raise ValueError("Duplicate or empty alias")
            seen.add(target)
    print(f"{len(keep)} retained, {len(records)} pinned, {len(seen)} routed names")


def prepare(source, selection, output):
    if output.exists():
        raise FileExistsError("Refusing to replace a catalog")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "ability-library-v1"
        stage.mkdir()
        for spec in curation.SOURCES:
            src = source / spec["repo"].split("/")[1] / "skill"
            if src.is_symlink() or not src.is_dir():
                raise ValueError("Missing source directory")
            files = {}
            for path in src.rglob("*"):
                if path.is_symlink():
                    raise ValueError("No symlinks in bundles")
                if path.is_file():
                    files[path.relative_to(src).as_posix()] = path.read_bytes()
            if skillpack.manifest(files)["digest"] != spec["digest"]:
                raise ValueError("The selected files do not match the reviewed commit")
            (stage / (spec["digest"][:24] + ".zip")).write_bytes(skillpack.make_zip(files))
        config = json.loads(selection.read_text(encoding="utf-8"))
        if set(config) - {"schema", "keep", "aliases"}:
            raise ValueError("Unexpected selection keys")
        (stage / "selection.json").write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        verify(stage)
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        verify(args.output)
    elif args.source and args.selection:
        prepare(args.source, args.selection, args.output)
    else:
        parser.error("provide --check or --source and --selection")
