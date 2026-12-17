"""Interactive setup for the local QwenWork and WorkBuddy MCP registries.

Only an explicit action after verified OAuth replaces mcpServers.edone. Preserve
neighbouring entries and keep just the previous edone entry for rollback.
"""
from __future__ import annotations
import argparse,ctypes,http.client,json,os,stat,subprocess,sys,tempfile
from pathlib import Path
if __package__:
    from . import edone_login as login
else:
    import edone_login as login

NAMES={"qwen":("千问办公",".qwenworkcn"),"buddy":("WorkBuddy",".workbuddy")}
check=login.check
def unique(items):
    data={}
    for k,v in items:
        check(k not in data,"配置存在重复字段，请先检查。")
        data[k]=v
    return data
def parse(raw):
    data=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_constant=lambda _:check(False))
    check(isinstance(data,dict) and isinstance(data.get("mcpServers"),dict),"请先在客户端启用 MCP，并创建标准 mcpServers 配置。")
    return data

def target(client):
    home=Path.home()/NAMES[client][1]
    check(home.is_dir() and not home.is_symlink(),"未找到该客户端的本机配置目录。")
    return home/"mcp.json"
def load(path):
    check(not path.is_symlink() and path.is_file(),"找不到普通的 mcp.json 文件。请先在客户端启用 MCP。")
    st=path.stat()
    check(stat.S_ISREG(st.st_mode) and st.st_size<=2097152 and st.st_nlink==1,"配置文件不符合安全写入条件。")
    if os.name!="nt":check(st.st_uid==os.getuid(),"此配置文件不属于当前用户。")
    raw=path.read_bytes()
    return raw,parse(raw)
def match_config(old,new):
    return old==new or (isinstance(old,dict) and old.get("url") in ("https://"+login.MCP+"/mcp","https://"+login.MCP+"/mcp/full")
        and not old.get("command") and not old.get("disabled") and old.get("enabled",True))
def command(client):
    return dict(type="stdio",command=sys.executable,args=["-B","-s","-E",str(Path(__file__).with_name("edone_bridge.py").resolve()),
                                                       "stdio","--oauth","--profile",client])
def atomic(path,body,expected=None,*,reader=load):
    fd,tmp=tempfile.mkstemp(prefix=".edone-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(body);f.flush();os.fsync(f.fileno())
        if expected is not None:
            check(reader(path)[0]==expected,"客户端已修改配置，请重新运行。")
            if os.name=="nt":
                # Preserve the destination ACL on Windows.
                check(ctypes.windll.kernel32.ReplaceFileW(str(path),tmp,None,0,None,None),
                      "配置文件正在使用，请保存工作并退出客户端后重试。")
            else:os.replace(tmp,path)
        else:
            check(not path.exists() and not path.is_symlink(),"已存在恢复数据，未覆盖。")
            os.link(tmp,path)
        check(path.read_bytes()==body,"写入后校验失败，请保留备份。")
    finally:Path(tmp).unlink(missing_ok=True)
def encode(data,original):
    return (json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode(
        "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8")
def backup(v):return v.file.with_suffix(".previous")
def archive(vault):
    file=backup(vault)
    login.secure_file(file)
    check(file.exists(),"没有找到此设备的恢复副本。")
    return json.loads(login.protect(file.read_bytes(),False))

def merge(path,vault,after,original):
    with vault.locked():
        raw,data=load(path)
        check(original==raw,"原始配置已经变化，已停止写入。")
        entries=data["mcpServers"]
        before=entries.get("edone")
        check("edone" not in entries or match_config(before,after),"检测到不同用途或已关闭的同名项，未自动替换。")
        if before==after:return "配置已一致，无需修改。"
        saved={"path":str(path),"before":before,"after":after}
        buf=json.dumps(saved,ensure_ascii=False,separators=(",",":")).encode()
        check(len(buf)<14000,"原有 edone 配置太大，请手动检查。")
        file=backup(vault)
        if file.exists():
            check(archive(vault)==saved,"发现其他版本的恢复副本，请先核对。")
        else:atomic(file,login.protect(buf,True))
        entries["edone"]=after
        atomic(path,encode(data,raw),raw)
        check(load(path)[1]==data,"保存结果与预期不一致，请使用恢复选项。")
    return "已验证并更新 edone。请在客户端重新加载连接，按提示信任本机脚本。"

def restore(path,vault):
    with vault.locked():
        raw,data=load(path)
        saved=archive(vault)
        entries=data["mcpServers"]
        check(saved["path"]==str(path) and entries.get("edone")==saved["after"],
              "客户端配置已变更，未覆盖当前条目。")
        if saved["before"] is None:del entries["edone"]
        else:entries["edone"]=saved["before"]
        atomic(path,encode(data,raw),raw)
        check(load(path)[1]==data,"请保留备份并检查配置。")
        backup(vault).unlink()
    return "已恢复原来的 edone 条目。旧令牌是否有效以服务器为准。请在 MCP 管理页撤销不用的 OAuth 授权。"

def probe(config,**kw):
    def message(method,id=None,params=None):
        return json.dumps({"method":method,"jsonrpc":"2.0",**({"id":id} if id else {}),"params":params or {}})
    inputs=[message("initialize",1,dict(protocolVersion="2025-11-25",capabilities={},
            clientInfo=dict(name="EDone setup",version="1.0"))),message("notifications/initialized"),message("tools/list",2)]
    p=subprocess.run([config["command"],*config["args"]],input=("\n".join(inputs)+"\n").encode(),
                     capture_output=True,timeout=75,check=False,**kw)
    check(p.returncode==0,"无法启动已登录的桥接，请在终端检查 status 和工作目录。")
    rows=[json.loads(s) for s in p.stdout.splitlines() if s.strip()]
    check(len(rows)==2 and [r.get("id") for r in rows]==[1,2] and
          rows[0].get("result",{}).get("serverInfo",{}).get("name")=="edone","MCP 初始化未通过，请核实授权。")
    names={t["name"] for t in rows[1].get("result",{}).get("tools",[])}
    check({"edone.catalog","edone.describe"}<=names and names.intersection({"edone.read","edone.write"}),
          "没有找到可执行的工具，请在授权页检查勾选的权限。")
    return len(names)

def run(client,action):
    name=NAMES[client][0]
    file=target(client)
    raw,data=load(file)
    cfg=command(client)
    old=data["mcpServers"].get("edone")
    print("EDone Team Space  /  "+name)
    if action!="restore":
        check("edone" not in data["mcpServers"] or match_config(old,cfg),"已有其他用途或已关闭的同名服务，未作改动。")
        ready=login.doctor("/mcp")
        for item in ready["checks"]:print("✓" if item["ok"] else "×",item["check"],item["note"])
        filing=login.filing()
        print(filing)
        if action=="check":
            print("接入类型",("OAuth 桥接" if old==cfg else "远程 MCP" if old else "尚未设置"))
        check(ready["ok"] and not filing.startswith("收到备案"),"网络或备案检查未通过，保留原有配置。")
        if action=="check":
            print("本机 Python 检查通过。此次未验证桌面客户端或个人登录。")
            return
    vault=login.Vault(client)
    if action=="restore":
        check(input("恢复原有 edone 条目？输入 RESTORE 继续 > ").strip()=="RESTORE","已取消。")
        print(restore(file,vault));return
    if not vault.status()["configured"]:login.login(vault)
    n=probe(cfg)
    print("已通过实际初始化和工具列表检查，入口数",n)
    if cfg==old:print("本机配置已是 OAuth 桥接。");return
    print("只更新",file,"中的 edone，保留其他服务。备份仅保存此条目的旧配置。")
    check(input("输入 OK 保存，其他输入将保留原配置 > ").strip().upper()=="OK","已保留原配置。")
    print(merge(file,vault,cfg,raw))

if __name__=="__main__":
    for channel in (sys.stdout,sys.stderr):
        if hasattr(channel,"reconfigure"):channel.reconfigure(encoding="utf-8")
    parser=argparse.ArgumentParser(description="EDone桌面客户端接入，可先执行 check。")
    parser.add_argument("client",choices=NAMES)
    parser.add_argument("action",choices=("check","connect","restore"),nargs="?",default="check")
    args=parser.parse_args()
    try:run(args.client,args.action)
    except login.LoginError as e:print(str(e),file=sys.stderr);sys.exit(1)
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError,EOFError,http.client.HTTPException,KeyboardInterrupt):
        print("接入未完成，请检查配置、网络与本机文件权限。",file=sys.stderr);sys.exit(1)
