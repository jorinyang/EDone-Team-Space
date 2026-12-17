"""Personal access for Windows clients that require a local MCP process.

Use only the standard EDone HTTPS origin. Never expose keys in a client
configuration or command line. No login via a browser or helper subprocess.
"""
import json,os,re,sys,subprocess,stat,getpass,warnings
from pathlib import Path
if __package__:
    from . import edone_login as login,edone_setup as setup,edone_bridge as api
else:
    import edone_login as login,edone_setup as setup,edone_bridge as api
check=login.check
APPS={"codex":"Codex","qwen":"千问办公","buddy":"WorkBuddy"}
BEGIN="# BEGIN EDONE PERSONAL BRIDGE"
END="# END EDONE PERSONAL BRIDGE"

def personal_token(value):
    check(isinstance(value,str) and re.fullmatch(r"ed_[a-zA-Z0-9_-]{43}",value.strip()),
          "请只输入个人令牌原值。不要带 Bearer、引号或换行。OAuth 凭证请使用专用授权流程。")
    return value.strip()

class Personal(login.Vault):
    def __init__(self,profile):
        check(profile in APPS and os.name=="nt","本机个人令牌助手仅支持 Windows。其他系统请用 OAuth。")
        super().__init__("personal-"+profile)
    def access(self):
        with self.locked():
            return personal_token(self.read().get("token"))
    def save(self,token):
        with self.locked():
            self.write(dict(token=personal_token(token),profile=self.profile,resource=self.resource))
    def discard(self):
        with self.locked():
            login.secure_file(self.file)
            self.file.unlink(missing_ok=True)

def cfg(client):
    return dict(type="stdio",command=sys.executable,args=["-B","-E","-s","-X","utf8",str(Path(__file__).resolve()),client,"stdio"])

def toml(raw):
    check(sys.version_info>=(3,11),"Codex 配置检查需要 Python 3.11 或更高版本。")
    import tomllib
    return tomllib.loads(raw.decode('utf-8-sig'))

def read_codex(path):
    check(path.is_file() and not path.is_symlink() and not path.parent.is_symlink(),"请先初始化 Codex 的个人配置。")
    st=path.stat()
    check(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size<=2097152,"配置文件不符合安全写入条件。")
    raw=path.read_bytes()
    return raw,toml(raw)

def section(entry):
    return ("\n"+BEGIN+'\n[mcp_servers.edone_local]\ncommand = '+json.dumps(entry["command"],ensure_ascii=False)+
            "\nargs = "+json.dumps(entry["args"],ensure_ascii=False)+'\nstartup_timeout_sec = 45\ntool_timeout_sec = 120\n'+END+"\n").encode("utf8")

def codex_merge(path,original,entry,restore=False):
    raw,c=read_codex(path)
    check(raw==original,"配置已更改，未执行覆盖。")
    block=section(entry)
    servers=c.get('mcp_servers',{})
    check(isinstance(servers,dict),"本机配置格式不受支持。")
    has=BEGIN.encode() in raw or END.encode() in raw or "edone_local" in servers
    if has:
        check(raw.count(block)==1,"已有不同的 edone_local 或标记段已修改。请先手动检查。")
        bare=raw.replace(block,b'',1)
        before=toml(bare)
        expected=dict(before)
        expected["mcp_servers"]=dict(before.get("mcp_servers",{}),edone_local=dict(
            command=entry["command"],args=entry["args"],startup_timeout_sec=45,tool_timeout_sec=120))
        check(c==expected,"相邻配置语义发生变化，未操作。")
        if not restore:return "Codex 已使用该配置。"
        after=bare
    else:
        check(not restore,"未找到由助手添加的 edone_local。")
        after=raw+block
        expected=dict(c)
        expected["mcp_servers"]=dict(servers,edone_local=dict(command=entry["command"],args=entry["args"],
            startup_timeout_sec=45,tool_timeout_sec=120))
        check(toml(after)==expected,"新条目无法独立添加。")
    setup.atomic(path,after,raw,reader=read_codex)
    check(read_codex(path)[0]==after,"保存结果与预期不一致，请检查。")
    return "已移除新增的 edone_local，其他配置保留。" if restore else "已新增 edone_local，原插件保留。"

def target(client):
    if client=="codex":
        base=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
        check(base.is_absolute(),"请使用绝对路径。")
        return base/"config.toml"
    return setup.target(client)

def validate(client):
    path=target(client)
    if client=="codex":
        raw,meta=read_codex(path)
    else:
        raw,meta=setup.load(path)
        existing=meta["mcpServers"].get("edone")
        check(existing is None or setup.match_config(existing,cfg(client)),"保留已停用或由其他程序管理的 edone 项。")
        if existing and existing.get('url'):
            check(existing['url']=="https://"+login.MCP+"/mcp","仅支持按需加载的主入口。")
    return path,raw

def install(client,token,path,raw):
    vault=Personal(client)
    config=cfg(client)
    # Verify authentication before touching the protected vault or either client.
    token=personal_token(token)
    env=dict(os.environ,EDONE_MCP_TOKEN=token)
    standard=dict(command=sys.executable,args=["-B","-E","-s","-X","utf8",
                  str(Path(__file__).with_name("edone_bridge.py").resolve()),"stdio"])
    setup.probe(standard,env=env)
    prior=vault.access() if vault.file.exists() else None
    vault.save(token)
    try:
        count=setup.probe(config)
        result=codex_merge(path,raw,config) if client=='codex' else setup.merge(path,vault,config,raw)
        return result+" 已验证入口数 "+str(count)+"。"
    except BaseException:
        if prior:vault.save(prior)
        else:vault.discard()
        raise

def restore(client):
    path=target(client);vault=Personal(client)
    if client=='codex':msg=codex_merge(path,read_codex(path)[0],cfg(client),True)
    else:msg=setup.restore(path,vault)
    vault.discard()
    return msg

def run(client,action):
    check(client in APPS,"不支持的客户端。")
    if action=="stdio":
        api.stdio(api.Client(Personal(client)))
        return
    if action=="restore":
        check(input("恢复 "+APPS[client]+" 的 EDone 条目并移除本机助手凭证？输入 RESTORE 继续 > ").strip()=="RESTORE","已取消。")
        print(restore(client))
        return
    path,raw=validate(client)
    print("EDone Team Space / "+APPS[client])
    print("配置格式已检查。个人令牌只用于 https://"+login.MCP+"/mcp 。")
    if action=="check":
        import ssl
        print("Python",sys.version.split()[0],"·",ssl.OPENSSL_VERSION)
        data=login.doctor('/mcp')
        for item in data["checks"]:print("✓" if item["ok"] else "×",item["check"],item["note"])
        print(login.filing())
        check(data["ok"],"TLS 或服务发现未通过，本次未写入配置。请检查网络和域名接入状态。")
        v=Personal(client)
        if v.file.exists():print("已通过本机进程初始化和工具列表检查。入口数",setup.probe(cfg(client)))
        else:print("尚未在此助手中设置授权。本次未检查其他客户端保存的令牌。")
        return
    check(action=="connect","请选择 check、connect 或 restore。")
    print("仅新增 edone_local。原 Codex 插件保留。" if client=="codex" else "只更新 edone，原条目用当前 Windows 账号加密保存。")
    print("使用当前 Windows 账号加密保存个人授权。请核实应用、设备、账号和授权范围。")
    check(input("输入 OK 开始，其他输入取消 > ").strip().upper()=="OK","已取消。")
    check(sys.stdin.isatty(),"请从自己的交互式终端输入。")
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        value=getpass.getpass("个人令牌原值（隐藏输入） > ")
    print(install(client,value,path,raw))
    print("保存正在进行的任务，再从客户端重载 MCP。助手不会自动关闭应用。")
if __name__=="__main__":
    for f in (sys.stdout,sys.stderr):
        if hasattr(f,"reconfigure"):f.reconfigure(encoding="utf-8")
    try:
        check(len(sys.argv)==3,"用法 edone_personal.py codex|qwen|buddy check|connect|restore")
        run(sys.argv[1],sys.argv[2])
    except (login.LoginError,api.BridgeError) as e:print(str(e),file=sys.stderr);sys.exit(1)
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError,EOFError,KeyboardInterrupt,getpass.GetPassWarning):
        print("未完成。请检查当前账号、配置文件、联网和本机 Python 环境。",file=sys.stderr);sys.exit(1)
