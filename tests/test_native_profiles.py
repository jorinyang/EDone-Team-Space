"""Adapter-level checks for the installed clients. Never launch a provider."""
from pathlib import Path
import subprocess
import sys

import pytest

from bridge import edone_bridge as b, edone_native as native


@pytest.mark.parametrize("version",["0.3.0-rc.2","0.4.0-alpha.1"])
def test_dsh_accepted_versions_bind_the_exact_runtime(tmp_path,monkeypatch,version):
    binary=tmp_path/"bin.js"
    binary.write_text("// fixture",encoding="utf-8")
    instance=native.Native("DSH",tmp_path/"isolated",binary=str(binary),node=str(Path(sys.executable).resolve()))
    def probe(*args,**kwargs):
        return subprocess.CompletedProcess(args[0],0,stdout=output.encode("utf8"))
    monkeypatch.setattr(subprocess,"run",probe)
    output=version+"\n"
    assert instance.check()["version"]==version
    output="0.3.0-rc.2" if version.startswith("0.4.") else "0.4.0-alpha.1"
    with pytest.raises(b.BridgeError,match="版本已变化"):
        instance.check()
    for output in ("0.4.0-alpha.10","0.4.0-alpha.1 0.3.0-rc.2","0.4.0",""):
        with pytest.raises(b.BridgeError,match="尚未验证"):
            instance.check()
