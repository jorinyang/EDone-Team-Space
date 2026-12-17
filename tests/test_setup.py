from conftest import *
from bridge import edone_setup as setup
from bridge import edone_login as oauth
from bridge import edone_bridge as bridge
import json,subprocess

def test_json_update_restore_only_selected(tmp_path,monkeypatch,capsys):
    monkeypatch.setenv("EDONE_LOGIN_DIR",str(tmp_path/"auth"))
    previous=dict(type="http",url="https://mcp.team.example.test/mcp",headers={"Authorization":"Bearer old-value"})
    data=dict(mcpServers=dict(other=dict(command="existing",args=["demo"]),edone=previous),custom=dict(title="工作区"))
    v=oauth.Vault("qwen")
    f=tmp_path/"mcp.json"
    f.write_text(json.dumps(data),encoding="utf-8-sig")
    cfg=setup.command("qwen")
    bridge.main(["config","--profile","qwen"])
    assert json.loads(capsys.readouterr().out)["mcpServers"]["edone"]==cfg
    assert not set(cfg).intersection(("headers","env","token"))
    setup.merge(f,v,cfg,f.read_bytes())
    _,after=setup.load(f)
    assert after["mcpServers"]==dict(other=data["mcpServers"]["other"],edone=cfg)
    assert setup.archive(v)["before"]==previous
    if os.name=="nt":assert b"old-value" not in setup.backup(v).read_bytes()
    else:assert setup.backup(v).stat().st_mode&0o077==0
    after["mcpServers"]["added"]=dict(type="stdio")
    f.write_text(json.dumps(after),encoding="utf8")
    setup.restore(f,v)
    assert not setup.backup(v).exists()
    assert setup.load(f)[1]["mcpServers"]=={**data["mcpServers"],"added":dict(type="stdio")}
    assert setup.load(f)[1]["custom"]==data["custom"]
    assert not setup.backup(v).exists()

def test_abort_on_concurrent_change_or_occupied_name(tmp_path,monkeypatch):
    monkeypatch.setenv("EDONE_LOGIN_DIR",str(tmp_path/"creds"))
    f=tmp_path/"mcp.json";v=oauth.Vault("buddy");cfg=setup.command("buddy")
    f.write_text('{"mcpServers":{}}',encoding="utf8")
    raw=f.read_bytes()
    f.write_text('{"mcpServers":{"edone":{"command":"other"}}}',encoding="utf8")
    for value in (raw,f.read_bytes()):
        with pytest.raises(oauth.LoginError):setup.merge(f,v,cfg,value)
    assert not setup.backup(v).exists()
    assert setup.load(f)[1]["mcpServers"]["edone"]["command"]=="other"
    f.write_bytes(raw)
    setup.merge(f,v,cfg,raw)
    f.write_text('{"mcpServers":{"edone":{"command":"other"}}}',encoding="utf8")
    with pytest.raises(oauth.LoginError):setup.restore(f,v)
    assert setup.load(f)[1]["mcpServers"]["edone"]["command"]=="other"
    with pytest.raises(oauth.LoginError):setup.parse(b'{"mcpServers":{},"mcpServers":{}}')

def test_setup_probe_uses_no_business_calls(monkeypatch):
    def call(cmd,**kw):
        values=[json.loads(x) for x in kw["input"].splitlines()]
        assert [o["method"] for o in values]==["initialize","notifications/initialized","tools/list"]
        assert cmd[-1]=="buddy"
        items=[dict(id=1,result=dict(serverInfo=dict(name="edone"))),
            dict(id=2,result=dict(tools=[dict(name=n) for n in ("edone.catalog","edone.describe","edone.read")]))]
        return subprocess.CompletedProcess(cmd,0,"\n".join(json.dumps(o) for o in items).encode(),b"")
    monkeypatch.setattr(subprocess,"run",call)
    assert setup.probe(setup.command("buddy"))==3

@pytest.mark.parametrize("success,blocked",[(False,False),(True,True),(True,False)])
def test_diagnosis_limits_and_never_writes(tmp_path,monkeypatch,capsys,success,blocked):
    f=tmp_path/"mcp.json"
    raw=b'{"mcpServers":{}}'
    f.write_bytes(raw)
    monkeypatch.setattr(setup,"target",lambda _:f)
    monkeypatch.setattr(oauth,"doctor",lambda path:dict(ok=success,checks=[]))
    monkeypatch.setattr(oauth,"filing",lambda:"收到备案阻断页面" if blocked else "HTTP 308")
    monkeypatch.setattr(oauth,"Vault",lambda *a:pytest.fail("credentials accessed"))
    for action in ("check","connect"):
        if success and not blocked:
            if action=="check":
                setup.run("buddy",action)
                assert "此次未验证" in capsys.readouterr().out
        else:
            with pytest.raises(oauth.LoginError,match="保留原有配置"):setup.run("buddy",action)
        assert f.read_bytes()==raw


@pytest.mark.skipif(sys.version_info<(3,11),reason="Codex TOML checks require 3.11")
def test_codex_add_remove_retains_other_toml(tmp_path):
    from bridge import edone_personal as p
    path=tmp_path/"config.toml"
    raw=b'# keep\r\n[mcp_servers.example]\r\nargs=["--test"]\r\ncommand="my-tool"\r\n'
    path.write_bytes(raw)
    entry=p.cfg("codex")
    p.codex_merge(path,raw,entry)
    v,c=p.read_codex(path)
    assert "edone_local" in c["mcp_servers"] and c["mcp_servers"]["example"]["command"]=="my-tool"
    assert b"edone_personal.py" in v and b"Bearer" not in v
    with pytest.raises(oauth.LoginError):p.codex_merge(path,raw,entry)
    p.codex_merge(path,v,entry,restore=True)
    assert path.read_bytes()==raw
    conflict=raw+b'\n[mcp_servers.edone_local]\ncommand="custom"'
    path.write_bytes(conflict)
    with pytest.raises(oauth.LoginError):p.codex_merge(path,conflict,entry)
    assert path.read_bytes()==conflict

def test_desktop_personal_only_accepts_a_complete_token():
    from bridge import edone_personal as p
    for v in ("bad","Bearer ed_"+"C"*43,"ed_oa_"+"a"*43,"ed_"+"a"*41):
        with pytest.raises(oauth.LoginError):p.personal_token(v)
    assert p.personal_token("ed_"+"A"*43)=="ed_"+"A"*43


def test_windows_launchers_use_validated_path_before_default_interpreter():
    from deployment.package_bridge import launcher
    for app,personal in [('qwen',True),('qwen',False),('codex',True),('buddy',False)]:
        for action in ("connect","restore","check"):
            s=launcher(app,action,personal).decode("ascii")
            assert s.index("%%~$PATH:I")<s.index('sys.version_info')<s.index('py.exe" -3')
            assert 'if defined EDONE_PYTHON goto unavailable' in s
            assert 'goto done\r\n:fallback' in s and 'if errorlevel 1 goto fallback' in s
            assert s.count('py" '+app+' '+action+'\r\n')==2
            assert 'TLS' not in s and 'Bearer' not in s
