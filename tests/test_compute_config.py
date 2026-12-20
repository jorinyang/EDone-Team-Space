"""Deployment artifacts never contain working credentials or mutable image tags."""
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys

import pytest

from deployment.compute_config import main
from server import compute_gateway as G
from server.compute_config import read_config, validate
from server.core import Problem

ROOT=Path(__file__).resolve().parents[1]


def test_compose_is_private_and_pinned():
    text=(ROOT/"deployment"/"compute.compose.yml").read_text(encoding="utf8")
    images=re.findall(r"^\s+image:\s*(.*)$",text,re.M)
    assert len(images)==3
    assert all(re.fullmatch(r"[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}",image) for image in images)
    assert text.count("ports:")==1 and "127.0.0.1:" in text
    assert "internal: true" in text and "RUN_MODE: standard" in text
    assert 'SECURITY_URL_ALLOWLIST_ENABLED: "true"' in text
    assert 'GATEWAY_LOG_UPSTREAM_ERROR_BODY: "false"' in text


def test_env_generator(tmp_path,capsys):
    file=tmp_path.resolve()/"private.env"
    cmd=["init","--file",str(file),"--admin","admin@example.invalid","--host","api.deepseek.com"]
    main(cmd)
    values=dict(line.split("=",1) for line in file.read_text().splitlines())
    assert values["EDONE_GATEWAY_HOSTS"]=="api.deepseek.com"
    secrets=[v for k,v in values.items() if k.endswith(("PASSWORD","JWT","TOTP"))]
    assert len(set(secrets))==5 and min(map(len,secrets))>=32
    if os.name=="posix":assert file.stat().st_mode&0o777==0o600
    before=file.read_bytes()
    with pytest.raises(SystemExit):main(cmd)
    assert file.read_bytes()==before
    out=capsys.readouterr()
    assert all(value not in out.out+out.err for value in secrets)


@pytest.mark.skipif(os.name!="posix" or getattr(os,"geteuid",lambda:0)()==0, reason="unprivileged POSIX reader")
def test_read_only_check_in_traversable_directory(tmp_path):
    parent=tmp_path.resolve()/"private"
    parent.mkdir(mode=0o700)
    file=parent/"channels.json"
    file.write_text('{"origin":"http://127.0.0.1:19326","channels":{"demo":"offline-example-only"}}')
    file.chmod(0o640)
    try:
        parent.chmod(0o711)
        # Mock the group reader by removing directory read from the owner.
        parent.chmod(0o111)
        main(["check","--file",str(file)])
        with pytest.raises(SystemExit):
            main(["drop","--file",str(file),"--name","demo"])
    finally:
        parent.chmod(0o700)


def test_channel_rotation_without_printing_secrets(tmp_path,monkeypatch,capsys):
    file=tmp_path.resolve()/"gateway.json"
    monkeypatch.setenv("EDONE_SUB2API_CONFIG",str(file))
    chosen=["--file",str(file)]
    put=["put",*chosen,"--name","school","--stdin"]
    v1="fake-restricted-channel-001"
    v2="fake-restricted-channel-002"
    def write(value, *extra):
        monkeypatch.setattr(sys,"stdin",StringIO(value+"\n"))
        main([*put,*extra])
    write(v1)
    assert G.connect("school")==("http://127.0.0.1:19326",v1)
    with pytest.raises(SystemExit):write(v2)
    with pytest.raises(SystemExit):write(v2,"--rotate","--origin","https://elsewhere.invalid")
    with pytest.raises(SystemExit):write("sk-edc-"+"x"*43,"--rotate")
    assert G.connect("school")[1]==v1
    write(v2,"--rotate")
    assert G.connect("school")[1]==v2
    main(["check",*chosen])
    main(["drop",*chosen,"--name","school"])
    with pytest.raises(Problem):G.connect("school")
    assert read_config(file)[1]=={}
    output=capsys.readouterr()
    assert not any(secret in output.out+output.err for secret in (v1,v2))


def test_config_rejects_ambiguous_or_unprotected_paths(tmp_path):
    path=tmp_path.resolve()/"gateway.json"
    path.write_text('{"origin":"http://127.0.0.1","channels":{},"channels":{}}')
    with pytest.raises(ValueError):read_config(path)
    path.write_text(json.dumps({"origin":"http://127.0.0.1","channels":{}}))
    if os.name=="posix":
        path.chmod(0o644)
        with pytest.raises(ValueError):read_config(path)
        path.chmod(0o640)
        link=path.with_name("other")
        link.symlink_to(path)
        with pytest.raises(ValueError):read_config(link)
    assert read_config(path)[0]=="http://127.0.0.1"
    for bad in ("ftp://127.0.0.1","https://secret@other","https://a/?x","https://a/#x",
                "http://10.0.0.9","https://a/path","http://127.0.0.1:0","https://a\\b",
                "https://a\r\nx=y","https://a:99999"):
        with pytest.raises(ValueError):validate(bad,{})
    assert validate("https://gateway.example.invalid/",{})[0]=="https://gateway.example.invalid"
