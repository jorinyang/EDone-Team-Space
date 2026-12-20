"""Validation shared by the gateway transport and the offline operator CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit

MAX_SIZE = 131072
CHANNEL = re.compile(r"[a-zA-Z0-9_-]{1,48}")


def validate(origin, channels):
    if not isinstance(origin, str) or not re.fullmatch(r"[!-~]+", origin) or "\\" in origin:
        raise ValueError
    url = urlsplit(origin)
    if (not url.hostname or url.path not in ("", "/") or url.username is not None or
            url.password is not None or "?" in origin or "#" in origin or url.port == 0 or
            not (url.scheme == "https" or url.scheme == "http" and url.hostname in ("127.0.0.1", "::1"))):
        raise ValueError
    if not isinstance(channels, dict) or len(channels) > 100:
        raise ValueError
    for name, value in channels.items():
        if (not isinstance(name, str) or not CHANNEL.fullmatch(name) or not isinstance(value, str)
                or not re.fullmatch(r"[!-~]{16,512}", value) or value.startswith("sk-edc-")):
            raise ValueError
    return origin.rstrip("/"), channels


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def read_config(path: Path):
    # The file can rotate while a request starts. Verify the same descriptor we read.
    if not path.is_absolute() or not path.is_file() or path.is_symlink():
        raise ValueError
    flags = os.O_RDONLY | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_BINARY",0)
    with os.fdopen(os.open(path,flags),"rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SIZE or
                os.name == "posix" and info.st_mode & 0o027):
            raise ValueError
        raw = stream.read(MAX_SIZE+1)
    if len(raw)>MAX_SIZE:
        raise ValueError
    data = json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_unique)
    if not isinstance(data,dict) or set(data)!={"origin","channels"}:
        raise ValueError
    return validate(data["origin"],data["channels"])
