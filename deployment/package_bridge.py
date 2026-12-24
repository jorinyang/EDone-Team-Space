"""Produce the exact same offline, stdlib-only client package for a release and the signed-in website."""
from __future__ import annotations

import argparse
import hashlib
import io
import zipfile
from pathlib import Path

SOURCES = ("README.md", "edone_bridge.py", "edone_history.py", "edone_login.py",
           "edone_memory.py", "edone_collab.py", "edone_visible.py", "edone_native.py", "Personal-Handoff.html",
           "edone_setup.py", "edone_window.py", "edone_personal.py")
BRIDGE = Path(__file__).resolve().parent.parent / "bridge"
APPS = {"qwen": "QwenWork", "buddy": "WorkBuddy"}
ACTIONS = ("check", "connect", "restore")


def launcher(app, action,personal=False):
    assert (app in APPS or personal and app=="codex") and action in ACTIONS
    lines = [
        "@echo off", "setlocal EnableExtensions DisableDelayedExpansion", "chcp 65001 >nul",
        "title EDone - "+APPS.get(app,"Codex")+" - "+action,
        'if not exist "%~dp0edone_setup.py" goto missing',
        'set "_edone_py="',
        'for %%I in (python.exe) do set "_edone_py=%%~$PATH:I"',
        'if defined EDONE_PYTHON set "_edone_py=%EDONE_PYTHON%"',
        'if not defined _edone_py goto fallback',
        'if not exist "%_edone_py%" goto fallback',
        '"%_edone_py%" -B -I -c "import sys,ssl;sys.exit(0 if sys.version_info>=(3,11) else 1)" >nul 2>nul',
        'if errorlevel 1 goto fallback',
        '"%_edone_py%" -B -E -s -X utf8 "%~dp0edone_setup.py" '+app+" "+action,
        'goto done',
        ':fallback',
        'if defined EDONE_PYTHON goto unavailable',
        'if not exist "%SystemRoot%\\py.exe" goto unavailable',
        '"%SystemRoot%\\py.exe" -3 -B -E -s -X utf8 "%~dp0edone_setup.py" '+app+" "+action,
        'goto done',
        ':unavailable',
        'echo No compatible Python found. Install Python 3.11+ or set EDONE_PYTHON to a trusted python.exe path.',
        'pause', 'exit /b 1',
        ':done',
        'set "rc=%errorlevel%"',
        'if not "%rc%"=="0" echo Setup stopped. Check Python 3.11 or newer, network and file access.',
        'pause', 'exit /b %rc%', ':missing',
        'echo Please extract the entire ZIP into a permanent folder first.',
        'pause', 'exit /b 1',
    ]
    if personal:lines=[l.replace("edone_setup.py","edone_personal.py") for l in lines]
    return ("\r\n".join(lines)+"\r\n").encode("ascii")


def assemble():
    files = {name: (BRIDGE / name).read_bytes().replace(b"\r\n", b"\n") for name in SOURCES}
    for app, name in APPS.items():
        for action in ACTIONS:
            files[name + "-" + action.capitalize() + ".cmd"] = launcher(app, action)
    for app, name in {**APPS,"codex":"Codex"}.items():
        for action in ACTIONS:files[name+"-Personal-"+action.capitalize()+".cmd"]=launcher(app,action,True)
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(buf).hexdigest()}  {name}\n" for name, buf in files.items()
    ).encode("ascii")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, (2026,12,17,0,0,0))
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("zip", type=Path, help="new archive path")
    args = cli.parse_args()
    package = assemble()
    with args.zip.open("xb") as stream:
        stream.write(package)
    print(hashlib.sha256(package).hexdigest(), args.zip.name)
