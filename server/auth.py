"""DingTalk SSO with host-only cookies and a one-use, browser-bound site ticket."""
from __future__ import annotations
from functools import lru_cache
from urllib.parse import urlencode, urlsplit, quote, unquote
from collections import deque
import hmac, secrets, threading, httpx
from fastapi import Request
from fastapi.responses import RedirectResponse,HTMLResponse
from .core import *

DOMAIN=os.environ.get('EDONE_DOMAIN','team.example.test')
HOSTS={s:s+'.'+DOMAIN for s in 'work kb case project context courses mcp auth api static ability'.split()}
HOST_SET=set(HOSTS.values())
WEB_HOSTS=HOST_SET-{HOSTS['static'],HOSTS['api'],HOSTS['auth']}
AUTH='https://'+HOSTS["auth"]
CALLBACK=AUTH+'/callback'
COOKIE="__Host-edone"
FLOW="__Host-edone-flow"
NONCE="__Host-edone-ding"
TTL=12*3600
MEMBERSHIP_TTL=3600
ticket=lambda:secrets.token_urlsafe(32)
class Limiter:
    def __init__(self):
        self.lock=threading.Lock();self.q={}
    def use(self,bucket,limit,seconds=60):
        t=time.monotonic()
        with self.lock:
            if len(self.q)>15000:
                self.q={k:v for k,v in self.q.items() if v and t-v[-1]<300}
            events=self.q.setdefault(bucket,deque())
            while events and events[0]<t-seconds:events.popleft()
            require(len(events)<limit,"请求过于频繁，请稍后再试",429)
            events.append(t)
rate=Limiter()
def host(request):
    value=request.headers.get("host","").lower()
    require(value in HOST_SET,'无效的访问域名',400)
    return value
def remote(request):
    return request.client.host if request.client else "unknown"
def cookie(response,name,value,age=TTL):
    response.set_cookie(name,value,max_age=age,secure=True,httponly=True,samesite="lax",path='/')
def goto(url):
    return RedirectResponse(url,status_code=303,headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer"})
def safe_next(target):
    v=target or "/"
    try:
        require(isinstance(v,str) and len(v)<=1800,"无效回跳路径",400)
        for _ in range(3):
            require(v.startswith('/') and not v.startswith('//') and '\\' not in v and not re.search(r'[\x00-\x1f\x7f]',v)
                    and not v.lower().startswith(('/sso/','/callback','/auth/')),'无效回跳路径',400)
            v=unquote(v)
    except (ValueError,UnicodeError):raise Problem(400,'无效的访问路径')
    return target or "/"
def clear_expired(db):
    t=now()
    from .oauth import cleanup
    cleanup(db)
    for table in ("logins","auth_states","dedup","homework_tickets"):
        db.execute("DELETE FROM "+table+" WHERE expires<=?",(t,))
def state(db,value,kind,domain,target,link,ttl=300):
    insert(db,'auth_states',dict(hash=digest(value),kind=kind,host=domain,target=target,link=link,expires=now()+ttl))
def consume(db,val,kind):
    require(val and isinstance(val,str) and len(val)<150,"登录参数不完整，请重新登录",400)
    with transaction(db):
        rec=one(db,"SELECT * FROM auth_states WHERE hash=? AND kind=? AND expires>?",(digest(val),kind,now()))
        require(rec,'登录链接已过期或已使用，请重新登录',401)
        db.execute("DELETE FROM auth_states WHERE hash=?",(digest(val),))
        return rec

def exchange_code(code):
    require(code and len(code)<2048,"钉钉未返回登录授权码",401)
    try:
        with httpx.Client(timeout=12,trust_env=False) as client:
            result=client.post("https://api.dingtalk.com/v1.0/oauth2/userAccessToken",json={
                "clientId":os.environ["DING_KEY"],"clientSecret":os.environ["DING_SECRET"],
                "code":code,"grantType":"authorization_code"}).json()
            require(result.get('accessToken'),"钉钉授权未完成，请重新扫码",401)
            profile=client.get("https://api.dingtalk.com/v1.0/contact/users/me",
                               headers={'x-acs-dingtalk-access-token':result['accessToken']}).json()
            union=profile.get("unionId")
            require(union,"请检查钉钉应用的用户基础信息权限",403)
            person=legacy("user/getbyunionid",dict(unionid=union))
            require(person.get('userid'),"此账号不在EDone团队或不在应用可见范围内")
            data=verify_member(person["userid"])
            require(data.get("unionid")==union,"钉钉身份校验未通过")
            return data
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        raise Problem(503,"暂时无法向钉钉核实身份，请稍后重试") from None

_token_lock=threading.Lock()
_app_token=("",0)
def get_token(refresh=False):
    global _app_token
    with _token_lock:
        if _app_token[1]<=now() or refresh:
            data=httpx.post('https://api.dingtalk.com/v1.0/oauth2/accessToken',json={
               "appKey":os.environ["DING_KEY"],"appSecret":os.environ["DING_SECRET"]},timeout=10,trust_env=False).json()
            require(data.get("accessToken"),"暂时无法取得企业凭证",503)
            _app_token=data['accessToken'],now()+max(20,int(data.get('expireIn',7200))-180)
        return _app_token[0]
def legacy(api,args):
    try:
        for retry in (False,True):
            data=httpx.post("https://oapi.dingtalk.com/topapi/"+api,params={'access_token':get_token(retry)},
                            json=args,timeout=10,trust_env=False).json()
            if data.get("errcode") not in (40014,42001):break
    except (httpx.HTTPError,ValueError,KeyError,TypeError):raise Problem(503,"暂时无法核验钉钉成员状态") from None
    if data.get('errcode') in (40004,60121,60103,40035,50002,60102,60111):
        raise Problem(403,"账号不在企业应用可见范围内")
    require(data.get('errcode')==0,"钉钉成员校验未完成，请检查企业应用授权",503)
    return data.get("result") or {}
def verify_member(ding):
    info=legacy("v2/user/get",{"userid":ding,"language":"zh_CN"})
    require(info.get("userid")==ding and info.get("active") is not False and info.get("name"),
            "该账号不是当前企业的有效成员")
    return info
def ensure_user(db,profile,login=True):
    ding=profile["userid"];name=flat(profile["name"],120)
    with transaction(db):
        user=one(db,"SELECT * FROM users WHERE ding=?",(ding,))
        if not user:
            uid=key("u_")
            role="admin" if hmac.compare_digest(ding.encode(),os.environ["DING_ADMIN"].encode()) else "member"
            insert(db,"users",dict(id=uid,ding=ding,name=name,role=role,active=1,created=now(),seen=now() if login else 0,verified=now()))
        else:
            uid=user["id"]
            require(user["active"],"账号已被管理员暂停")
            update(db,"users",uid,dict(name=name,verified=now(),seen=now() if login else user["seen"]))
        return one(db,"SELECT * FROM users WHERE id=?",(uid,))
def renew_membership(db,user):
    require(user["active"],"此账号已暂停",403)
    if now()-user['verified']<MEMBERSHIP_TTL:return
    try:profile=verify_member(user["ding"])
    except Problem as e:
        if e.status==403:
            with transaction(db):
                db.execute('DELETE FROM logins WHERE uid=?',(user['id'],))
                db.execute("UPDATE tokens SET revoked=? WHERE uid=? AND revoked IS NULL",(now(),user["id"]))
                db.execute("UPDATE compute_keys SET revoked=? WHERE uid=? AND revoked IS NULL",(now(),user["id"]))
        raise
    db.execute("UPDATE users SET verified=?,name=? WHERE id=?",(now(),flat(profile["name"],120),user["id"]))

def open_login(db,uid,domain,family,expires):
    token=ticket()
    insert(db,'logins',dict(hash=digest(token),uid=uid,host=domain,family=family,expires=expires,csrf=ticket()))
    return token
def web(db,request,required=True,mutate=False):
    domain=host(request)
    val=request.cookies.get(COOKIE,'')
    user=one(db,'''SELECT u.*,l.csrf,l.family,l.expires FROM logins l JOIN users u ON l.uid=u.id
        WHERE l.hash=? AND l.host=? AND l.expires>? AND u.active=1''',(digest(val),domain,now())) if val else None
    if not required and not user:return None
    require(user,"请通过钉钉登录",401)
    renew_membership(db,user)
    if mutate:
        require(request.headers.get('origin')=='https://'+domain and
          hmac.compare_digest(request.headers.get("x-edone-csrf","").encode(),user["csrf"].encode()),"请刷新页面后再提交")
    return Context(db,user)

def bearer(db,request):
    val=request.headers.get('authorization','')
    require(len(request.headers.getlist("authorization"))==1 and val[:7].lower()=="bearer "
            and val[7:].startswith("ed_") and len(val)<180,'请通过 OAuth 登录或使用个人 MCP 令牌',401)
    tok=one(db,"""SELECT t.id token_id,t.scopes,t.last_used,t.digest AS token_hash,g.resource,u.*
        FROM tokens t JOIN users u ON u.id=t.uid LEFT JOIN oauth_grants g ON g.id=t.id
        WHERE t.digest=? AND t.revoked IS NULL AND t.expires>? AND u.active=1""",(digest(val[7:]),now()))
    require(tok,'令牌无效、已撤销或过期',401)
    if tok["token_id"].startswith("oa_") or tok["resource"] is not None:
        require(tok["resource"]=="https://"+host(request)+request.url.path,'此授权不适用于当前服务',401)
    renew_membership(db,tok)
    if not tok['last_used'] or tok['last_used']<now()-60:db.execute("UPDATE tokens SET last_used=? WHERE id=?",(now(),tok["token_id"]))
    rate.use("api:"+tok["token_id"],300)
    return Context(db,tok,"mcp",tok['token_id'],parsed(tok['scopes'],[]))

def launch(db,request,next="/"):
    domain=host(request);require(domain in WEB_HOSTS)
    target=safe_next(next)
    if web(db,request,False):return goto('https://'+domain+target)
    flow=ticket();verifier=ticket()
    state(db,flow,"launch",domain,target,digest(verifier))
    resp=goto(AUTH+"/start?flow="+flow)
    cookie(resp,FLOW,verifier,360)
    return resp
def issue_ticket(db,launch,user):
    val=ticket()
    state(db,val,"ticket",launch['host'],launch['target'],
          dump({"verifier":launch['link'],"family":user['family'],"uid":user['id']}),60)
    return goto("https://"+launch["host"]+"/sso/finish?ticket="+val)
def start(db,request,flow):
    require(host(request)==HOSTS["auth"])
    launch=consume(db,flow,'launch')
    current=web(db,request,False)
    if current:return issue_ticket(db,launch,current.user)
    nonce=ticket();value=ticket()
    state(db,value,"oauth",launch["host"],launch["target"],dump(dict(nonce=digest(nonce),verifier=launch['link'])))
    # Request only the user's identity. A DingTalk corpId hint requires the
    # extra corpid scope. Membership is checked server-side using this
    # enterprise's app token, user/getbyunionid and v2/user/get.
    url="https://login.dingtalk.com/oauth2/auth?"+urlencode({
         "client_id":os.environ["DING_KEY"],"redirect_uri":CALLBACK,"response_type":"code",
         "scope":"openid","prompt":"consent","state":value})
    r=goto(url);cookie(r,NONCE,nonce,360)
    return r
def callback(db,request):
    require(host(request)==HOSTS['auth'])
    st=consume(db,request.query_params.get('state'),"oauth")
    challenge=parsed(st['link'])
    require(hmac.compare_digest(challenge["nonce"], digest(request.cookies.get(NONCE,""))),"浏览器登录校验失败，请从原窗口重试")
    info=exchange_code(request.query_params.get('authCode') or request.query_params.get('code'))
    uid=ensure_user(db,info)
    family=key("f_")
    st['link']=challenge['verifier']
    with transaction(db):
        sid=open_login(db,uid["id"],HOSTS['auth'],family,now()+TTL)
        r=issue_ticket(db,st,dict(uid,family=family))
        cookie(r,COOKIE,sid);cookie(r,NONCE,'',0)
        audit(Context(db,uid),"login.dingtalk")
    return r
def finish(db,request,ticket):
    domain=host(request)
    st=consume(db,ticket,"ticket")
    link=parsed(st["link"])
    require(domain in WEB_HOSTS and domain==st["host"] and
            hmac.compare_digest(link['verifier'],digest(request.cookies.get(FLOW,''))),"跨域登录校验失败，请从原页面重新登录")
    with transaction(db):
        expiry=scalar(db,"SELECT expires FROM logins WHERE family=? AND host=? AND uid=? AND expires>?",
                      (link['family'],HOSTS["auth"],link['uid'],now()))
        require(expiry,'登录状态已过期',401)
        value=open_login(db,link['uid'],domain,link["family"],expiry)
    resp=goto("https://"+domain+safe_next(st["target"]))
    cookie(resp,COOKIE,value,max(1,expiry-now()));cookie(resp,FLOW,'',0)
    return resp

def logout(c):
    c.db.execute("DELETE FROM logins WHERE family=?",(c.user['family'],))
    audit(c,'logout')
def user_info(c):
    return dict(id=c.uid,name=c.user["name"],role=c.user["role"],allowed=c.allowed(),csrf=c.user.get('csrf'),
                expires=c.user.get('expires'),admin=c.admin)
