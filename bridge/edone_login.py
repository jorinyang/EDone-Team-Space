"""Local EDone OAuth for stdio-only clients. Requires only Python's standard library.

No automatic browser on startup and no server URLs from tool input. The device
authorization is confined to the selected MCP endpoint and a named profile.
"""
from __future__ import annotations
import base64, contextlib, ctypes, hashlib, hmac, http.client, http.server, json
import os, re, secrets, socket, ssl, stat, sys, tempfile, time, webbrowser
from pathlib import Path
from urllib.parse import parse_qs,urlencode,urlsplit

MCP="mcp.team.example.test"
AUTH="auth.team.example.test"
ISSUER="https://"+AUTH
PRM="/.well-known/oauth-protected-resource"
ASM="/.well-known/oauth-authorization-server"

class LoginError(Exception):pass
def check(ok,why="服务响应未通过校验，请核对入口并重新登录。"):
    if not ok:raise LoginError(why)
def endpoint(full=False):return "/mcp/full" if full else "/mcp"

def send(host,path,*,form=None,body=None,timeout=18):
    check(host in (MCP,AUTH) and path.startswith("/") and "//" not in path)
    headers={"Accept":"application/json","User-Agent":"EDone-Bridge/1.2"}
    raw=None
    if form is not None:
        raw=urlencode(form).encode("ascii")
        headers["Content-Type"]="application/x-www-form-urlencoded"
    elif body is not None:
        raw=json.dumps(body).encode()
        headers["Content-Type"]="application/json"
    conn=http.client.HTTPSConnection(host,timeout=timeout,context=ssl.create_default_context())
    try:
        conn.request("POST" if raw is not None else "GET",path,raw,headers)
        r=conn.getresponse()
        size=65536
        data=r.read(size+1)
        check(len(data)<=size)
        # Never follow a redirect, echo remote HTML, log URL parameters or expose request headers.
        try:
            value=json.loads(data) if data else {}
            if not isinstance(value,dict):value={}
        except (ValueError,UnicodeError,RecursionError):value={}
        return r.status,value,r.getheader("WWW-Authenticate","")
    finally:conn.close()

def metadata(path):
    resource="https://"+MCP+path
    status,prm,_=send(MCP,PRM+path)
    check(status==200 and prm.get("resource")==resource and prm.get("authorization_servers")==[ISSUER],"MCP 入口未返回匹配的授权信息。")
    status,meta,_=send(AUTH,ASM)
    check(status==200 and meta.get("issuer")==ISSUER and "S256" in meta.get("code_challenge_methods_supported",[]),
          "授权中心未提供可校验的 S256 授权信息。")
    for name,suffix in (("authorization","authorize"),("token","token"),("registration","register"),("revocation","revoke")):
        check(meta.get(name+"_endpoint")==ISSUER+"/oauth/"+suffix)
    return resource

def doctor(path):
    """No logins, DCR, issuer changes, writes or token reads."""
    rows=[]
    def step(name,result,note):
        rows.append({"check":name,"ok":result,"note":note})
    for host in (MCP,AUTH):
        phase="DNS"
        try:
            addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
            step(host+" · DNS",bool(addresses),"已找到服务地址")
            phase="TCP"
            with socket.create_connection((host,443),timeout=7) as raw:
                step(host+" · TCP",True,"443 已连接")
                phase="TLS"
                with ssl.create_default_context().wrap_socket(raw,server_hostname=host) as secure:
                    step(host+" · TLS",True,str(secure.version())+" · 域名和证书链通过校验")
        except ssl.SSLCertVerificationError:step(host+" · TLS",False,"证书校验失败，请核对日期、域名和受信任根证书。")
        except (OSError,ssl.SSLError) as e:
            step(host+" · "+phase,False,type(e).__name__+" · 请核对网络、代理和域名备案状态。")
    try:
        resource=metadata(path)
        step("OAuth 发现",True,"授权中心与资源地址匹配")
        status,_,challenge=send(MCP,path)
        ok=status==401 and ('resource_metadata="https://'+MCP+PRM+path+'"') in challenge
        step("匿名请求",ok,"预期的 401 · 已提供授权地址" if ok else "HTTP "+str(status)+" · 未收到正确授权提示")
    except (OSError,http.client.HTTPException,LoginError) as e:
        step("OAuth 发现",False,str(e) if isinstance(e,LoginError) else type(e).__name__+" · 尚未进入授权环节。")
    return {"ok":all(r["ok"] for r in rows),"checks":rows,"authenticated":False,
        "note":"本次检查只覆盖当前 Python 的网络路径，未读取凭证，也不代表其他客户端已经连通。"}

def protect(data,encrypt):
    if os.name!="nt":return data
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[("length",wintypes.DWORD),("value",ctypes.c_void_p)]
    mem=ctypes.create_string_buffer(data)
    source=Blob(len(data),ctypes.cast(mem,ctypes.c_void_p))
    output=Blob()
    fn=ctypes.windll.crypt32.CryptProtectData if encrypt else ctypes.windll.crypt32.CryptUnprotectData
    # CRYPTPROTECT_UI_FORBIDDEN, current Windows user only.
    check(fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(output)),"Windows 无法保护或解密此凭证，请用原账号重试。")
    try:return ctypes.string_at(output.value,output.length)
    finally:
        ctypes.memset(output.value,0,output.length)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(output.value))

def secure_file(p):
    check(not p.is_symlink(),"授权目录不能包含符号链接。")
    if p.exists():
        st=p.stat()
        check(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size<=16384,"授权文件无效。")
        if os.name!="nt":check(st.st_uid==os.getuid() and not st.st_mode&0o077,"授权文件应仅本人可读写。")

class Vault:
    def __init__(self,profile="default",full=False):
        check(isinstance(profile,str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,39}",profile),"设备名请使用小写字母、数字、下划线或短横线，以字母开头。")
        base=Path(os.getenv("EDONE_LOGIN_DIR") or (Path.home()/".edone-oauth")).expanduser()
        check(base.is_absolute() and not base.is_symlink(),"请使用独立的绝对授权目录。")
        base.mkdir(mode=0o700,parents=True,exist_ok=True)
        if os.name!="nt":
            st=base.stat()
            check(st.st_uid==os.getuid() and not st.st_mode&0o077,"授权目录须由本人独占。")
        self.path=endpoint(full)
        self.resource="https://"+MCP+self.path
        self.profile=profile
        self.file=base/("device-"+profile+("-all" if full else "-lazy")+".auth")
        self.lock=self.file.with_suffix(".lock")
    @contextlib.contextmanager
    def locked(self):
        secure_file(self.lock)
        fd=os.open(self.lock,os.O_CREAT|os.O_RDWR|getattr(os,"O_NOFOLLOW",0),0o600)
        try:
            if os.name=="nt":
                import msvcrt
                if os.stat(fd).st_size==0:os.write(fd,b".")
                os.lseek(fd,0,0)
                msvcrt.locking(fd,msvcrt.LK_LOCK,1)
            else:
                import fcntl
                fcntl.flock(fd,fcntl.LOCK_EX)
            yield
        finally:os.close(fd)
    def read(self):
        secure_file(self.file)
        check(self.file.exists(),"请先运行 edone_bridge.py login --profile "+self.profile+(" --full" if self.path.endswith("/full") else "")+"。")
        d=json.loads(protect(self.file.read_bytes(),False))
        check(d["resource"]==self.resource and d["profile"]==self.profile,"已有授权与当前设备或入口不一致，请重新登录。")
        return d
    def write(self,data):
        secure_file(self.file)
        raw=protect(json.dumps(data,separators=(",",":")).encode(),True)
        handle,name=tempfile.mkstemp(prefix=".saving-",dir=self.file.parent)
        try:
            with os.fdopen(handle,"wb") as f:
                f.write(raw);f.flush();os.fsync(f.fileno())
            os.replace(name,self.file)
        finally:Path(name).unlink(missing_ok=True)
    def exchange(self,client,**params):
        status,d,_=send(AUTH,"/oauth/token",form=dict(params,client_id=client,resource=self.resource))
        if status==400 or status==401:raise LoginError("授权失效或已撤销，请在终端重新登录。")
        check(status==200 and d.get("token_type")=="Bearer" and type(d.get("expires_in")) is int and 0<d["expires_in"]<=3600)
        check(re.fullmatch(r"ed_oa_[a-zA-Z0-9_-]{43}",d.get("access_token","")) and re.fullmatch(r"er_[a-zA-Z0-9_-]{43}",d.get("refresh_token","")))
        return dict(access=d["access_token"],refresh=d["refresh_token"],expires=int(time.time())+d["expires_in"],
                    profile=self.profile,resource=self.resource,client=client)
    def access(self):
        with self.locked():
            d=self.read()
            if d["expires"]<=time.time()+60:
                d=self.exchange(d["client"],grant_type="refresh_token",refresh_token=d["refresh"])
                self.write(d)
            return d["access"]
    def status(self):
        with self.locked():
            if not self.file.exists():return dict(profile=self.profile,configured=False)
            d=self.read()
            return dict(profile=self.profile,configured=True,resource=self.resource,
                access_expires=d["expires"],note="只检查本机授权记录。撤销状态以服务器为准。")
    def logout(self):
        with self.locked():
            d=self.read()
            status,_,_=send(AUTH,"/oauth/revoke",form=dict(client_id=d["client"],token=d["refresh"],token_type_hint="refresh_token"))
            check(status==200,"服务端未确认撤销，请在 MCP 管理中核对。")
            self.file.unlink()
        return dict(profile=self.profile,revoked=True)

class Callback(http.server.BaseHTTPRequestHandler):
    # Do not log the request, query, headers or authorization code.
    def log_message(self,*args):pass
    def setup(self):
        self.request.settimeout(4)
        super().setup()
    def do_GET(self):
        ok=False
        try:
            url=urlsplit(self.path)
            data=parse_qs(url.query,max_num_fields=8,keep_blank_values=True,strict_parsing=True)
            ok=bool(self.headers.get_all("Host")==[self.server.authority] and not url.netloc and not url.scheme
                and url.path==self.server.route and not url.fragment and data.get("iss")==[ISSUER]
                and len(data.get("state",[]))==1 and hmac.compare_digest(data["state"][0].encode(),self.server.state.encode())
                and (data.get("error")==["access_denied"] or (len(data.get("code",[]))==1
                    and re.fullmatch("[a-zA-Z0-9_-]{43}",data["code"][0]))))
        except (ValueError,KeyError,UnicodeError):pass
        if ok:self.server.answer=None if "error" in data else data["code"][0]
        status="已收到授权回复，请回到终端核对连接结果。" if ok else "回调校验失败，请回到发起连接的终端。"
        html=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>EDone Team Space</title>'
              '<main><h1>EDone Team Space</h1><p>'+status+'</p>可以关闭这个窗口。</main></html>').encode()
        self.send_response(200 if ok else 400)
        for k,v in (("Cache-Control","no-store"),("Referrer-Policy","no-referrer"),("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'"),
                    ("Content-Type","text/html; charset=utf-8"),("Content-Length",str(len(html)))):
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(html)

class Loopback(http.server.HTTPServer):
    allow_reuse_address=False
    def handle_error(self,*args):pass
    def server_bind(self):
        if os.name=="nt":self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

def login(vault,open_page=None):
    resource=metadata(vault.path)
    with vault.locked():
        check(not vault.file.exists(),"此设备已有授权。请先执行 logout，或换一个 --profile 设备名。")
    verifier=secrets.token_urlsafe(64)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with Loopback(("127.0.0.1",0),Callback) as server:
        server.state=secrets.token_urlsafe(32)
        server.authority="127.0.0.1:"+str(server.server_port)
        server.route="/oauth/callback/"+secrets.token_hex(16)
        server.timeout=.5
        redirect="http://"+server.authority+server.route
        status,registration,_=send(AUTH,"/oauth/register",body=dict(client_name="EDone Bridge · "+vault.profile,
            redirect_uris=[redirect],token_endpoint_auth_method="none",response_types=["code"],
            grant_types=["authorization_code","refresh_token"]))
        cid=registration.get("client_id","")
        check(status==201 and re.fullmatch(r"ec_[a-zA-Z0-9_-]{43}",cid)
              and registration.get("redirect_uris")==[redirect] and registration.get("token_endpoint_auth_method")=="none",
              "动态注册没有完成，请运行 doctor 检查授权中心。")
        url=ISSUER+"/oauth/authorize?"+urlencode(dict(response_type="code",client_id=cid,redirect_uri=redirect,
            resource=resource,scope="mcp",code_challenge=challenge,code_challenge_method="S256",state=server.state))
        if open_page:open_page(url)
        else:
            print("请在浏览器核对应用、回调地址与允许的工具。",file=sys.stderr)
            check(webbrowser.open(url),"无法启动默认浏览器，请在桌面环境执行登录。")
        end=time.monotonic()+600
        while not hasattr(server,"answer") and time.monotonic()<end:server.handle_request()
        check(hasattr(server,"answer"),"本次请求已超时，请重新登录。")
        check(server.answer,"已取消本次登录。")
        code=server.answer
    with vault.locked():
        check(not vault.file.exists(),"其他进程已完成登录。")
        vault.write(vault.exchange(cid,grant_type="authorization_code",code=code,code_verifier=verifier,redirect_uri=redirect))
    return dict(profile=vault.profile,authorized=True,resource=resource)

def filing():
    # Anonymous diagnostic only, never used for login or as a trusted signal.
    c=http.client.HTTPConnection(MCP,80,timeout=5)
    try:
        c.request("GET","/healthz",headers={"Accept":"text/html"})
        r=c.getresponse()
        body=r.read(16384)
        if r.status==403 and b"Non-compliance ICP Filing" in body:
            return "收到备案阻断页面，请由管理员到接入商控制台核实网站备案及接入状态。"
        return "HTTP "+str(r.status)+"，请以接入商的备案记录为准。"
    except (OSError,http.client.HTTPException):return "无法验证 HTTP 端口，请由管理员查询接入商的备案记录。"
    finally:c.close()
