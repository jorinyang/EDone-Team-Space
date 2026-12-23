"""MCP OAuth server. Per-device grants inherit live membership and tool permissions.

We never proxy a DingTalk token, fetch a client URL or follow a redirect from a client.
Only exact, operator-configured HTTPS callback URLs and local native apps are accepted.
"""
from __future__ import annotations
import base64, binascii, hmac, unicodedata
from urllib.parse import urlsplit, parse_qsl, urlencode, unquote_plus
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from . import auth, suite_catalog
from .core import *

router=APIRouter()
MCP="https://"+auth.HOSTS["mcp"]
ISSUER=auth.AUTH
ENDPOINTS=("/mcp","/mcp/full",*suite_catalog.PATHS)
RESOURCES=frozenset("https://"+auth.HOSTS[h]+path for h in ("mcp","api") for path in ENDPOINTS)
SCOPES=("mcp","mcp.read","mcp.write","offline_access")
METHODS=("none","client_secret_post","client_secret_basic")
GRANTS=("authorization_code","refresh_token")
ACCESS_TTL=3600
GRANT_TTL=30*86400
FLOW_TTL=600
CODE_TTL=90
CALLBACKS=frozenset(os.getenv("EDONE_OAUTH_CALLBACKS","").split())
NONCE="__Host-edone-consent-"
PROTECTED="/.well-known/oauth-protected-resource"

class OAuthProblem(Exception):
    def __init__(self,name,status=400):
        self.name=name
        self.status=status

def check(test,name="invalid_request",status=400):
    if not test:raise OAuthProblem(name,status)
def oauth_error(request,exc):
    headers={"Cache-Control":"no-store","Pragma":"no-cache"}
    if exc.status==401:headers["WWW-Authenticate"]='Basic realm="EDone OAuth"'
    return JSONResponse({"error":exc.name},status_code=exc.status,headers=headers)
def challenge(request):
    resource="https://"+auth.host(request)+PROTECTED+request.url.path
    auth_error=', error="invalid_token"' if request.headers.get("authorization") else ""
    return {"WWW-Authenticate":'Bearer resource_metadata="'+resource+'", scope="mcp"'+auth_error}
def protected(request):
    require(auth.host(request) in (auth.HOSTS["mcp"],auth.HOSTS["api"]),"未知的 MCP 地址",404)
def on_site(request,site):
    require(auth.host(request)==auth.HOSTS[site],"请使用正确的授权地址",404)
def meta(data):
    # Metadata is public. No CORS is exposed for account, credential or tool requests.
    return JSONResponse(data,headers={"Access-Control-Allow-Origin":"*","Cache-Control":"public, max-age=300"})

@router.api_route(PROTECTED,methods=["GET","HEAD"])
@router.api_route(PROTECTED+"/mcp",methods=["GET","HEAD"])
@router.api_route(PROTECTED+"/mcp/full",methods=["GET","HEAD"])
@router.api_route(PROTECTED+"/mcp/contest",methods=["GET","HEAD"])
@router.api_route(PROTECTED+"/mcp/catering",methods=["GET","HEAD"])
def resource_metadata(request:Request):
    protected(request)
    path=request.url.path[len(PROTECTED):] or "/mcp"
    name=suite_catalog.SUITES.get(suite_catalog.PATHS.get(path),{}).get("title","EDone Team Space MCP")
    return meta(dict(resource="https://"+auth.host(request)+path,
        authorization_servers=[ISSUER],scopes_supported=list(SCOPES[:3]),
        bearer_methods_supported=["header"],resource_name=name,
        resource_documentation=MCP+"/?tab=tokens"))

@router.api_route("/.well-known/oauth-authorization-server",methods=["GET","HEAD"])
def server_metadata(request:Request):
    on_site(request,"auth")
    return meta(dict(issuer=ISSUER,authorization_endpoint=ISSUER+"/oauth/authorize",
        token_endpoint=ISSUER+"/oauth/token",registration_endpoint=ISSUER+"/oauth/register",
        revocation_endpoint=ISSUER+"/oauth/revoke",response_types_supported=["code"],
        response_modes_supported=["query"],grant_types_supported=list(GRANTS),
        token_endpoint_auth_methods_supported=list(METHODS),revocation_endpoint_auth_methods_supported=list(METHODS),
        scopes_supported=list(SCOPES),code_challenge_methods_supported=["S256"],
        authorization_response_iss_parameter_supported=True,client_id_metadata_document_supported=False,
        service_documentation=MCP+"/?tab=tokens"))

def unique(items):
    data={}
    for k,v in items:
        check(k not in data)
        data[k]=v
    return data
def json_object(body):
    try:
        data=json.loads(body.decode("utf-8"),object_pairs_hook=unique,parse_constant=lambda _:check(False))
        check(isinstance(data,dict))
        return data
    except (ValueError,UnicodeError,RecursionError):raise OAuthProblem("invalid_client_metadata") from None
def form(body):
    try:
        return unique(parse_qsl(body.decode("utf-8"),keep_blank_values=True,encoding="utf-8",errors="strict",max_num_fields=32))
    except (ValueError,UnicodeError):raise OAuthProblem("invalid_request") from None
def machine(request,content,rate):
    on_site(request,"auth")
    auth.rate.use("oauth:"+request.url.path+":"+auth.remote(request),rate)
    check(request.headers.get("content-type","").partition(";")[0].strip().lower()==content)
    check(not request.url.query and int(request.headers.get("content-length","0"))<=16384)
def callback_type(uri):
    err="invalid_redirect_uri"
    check(isinstance(uri,str) and re.fullmatch(r"[!-~]{1,1500}",uri) and not re.search(r"[\\#]|%(?:0[ad]|00|5c)",uri,re.I),err)
    try:
        u=urlsplit(uri)
        query=parse_qsl(u.query,keep_blank_values=True,max_num_fields=16)
        port=u.port
    except (ValueError,UnicodeError):raise OAuthProblem(err) from None
    check(not u.username and not u.password and "@" not in u.netloc and not u.path.startswith("//")
          and not any(k.lower() in ("code","state","error","iss","access_token") for k,_ in query),err)
    if u.scheme=="https" and u.hostname and uri in CALLBACKS:return "https"
    check(u.scheme=="http" and u.hostname in ("localhost","127.0.0.1","::1")
          and port and 1024<=port<=65535 and re.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\]):[0-9]{4,5}",u.netloc),err)
    return "loopback"
def matches(callback,registered):
    kind=callback_type(callback)
    if callback in registered:return True
    if kind!="loopback":return False
    # RFC 8252 §7.3: only a native loopback port may vary. The actual URI is
    # bound byte-for-byte to the authorization code at the token endpoint.
    def without_port(url):return re.sub(r":\d+(?=/|\?|$)","",url,count=1)
    return any(x.startswith("http://") and without_port(callback)==without_port(x) for x in registered)
def valid_scope(scope,allowed=SCOPES):
    check(isinstance(scope,str) and len(scope)<=170,"invalid_scope")
    parts=set(scope.split())
    check(parts and parts<=set(allowed) and parts.intersection(SCOPES[:3]),"invalid_scope")
    return " ".join(v for v in SCOPES if v in parts)
def audience(value):
    check(isinstance(value,str) and len(value)<=500,"invalid_target")
    # Accept case differences in the scheme/host, never in a path.
    m=re.fullmatch(r"(?i:https://)([A-Za-z0-9.-]+)(/mcp(?:/[a-z]+)?)",value)
    check(m,"invalid_target")
    resource="https://"+m[1].lower()+m[2]
    check(resource in RESOURCES,"invalid_target")
    return resource
def enum_list(value,allowed,err):
    check(isinstance(value,list) and 1<=len(value)<=len(allowed) and all(v in allowed for v in value),err)
    return value
def cleanup(db):
    t=now()
    db.execute("DELETE FROM oauth_codes WHERE expires<?",(t-120,))
    db.execute("DELETE FROM oauth_refresh WHERE grant_id IN (SELECT id FROM oauth_grants WHERE valid_until<=?)",(t,))
    db.execute("""DELETE FROM oauth_clients WHERE touched<? AND NOT EXISTS(
        SELECT 1 FROM oauth_grants WHERE client=oauth_clients.id) AND NOT EXISTS(
        SELECT 1 FROM oauth_codes WHERE client=oauth_clients.id)""",(t-7*86400,))

def register(raw):
    data=json_object(raw)
    err="invalid_client_metadata"
    name=data.get("client_name") or "MCP 客户端"
    check(isinstance(name,str) and 1<=len(name.strip())<=100
          and all(not unicodedata.category(c).startswith("C") for c in name),err)
    redirects=data.get("redirect_uris")
    check(isinstance(redirects,list) and 1<=len(redirects)<=8,"invalid_redirect_uri")
    for uri in redirects:callback_type(uri)
    method=data.get("token_endpoint_auth_method","none")
    check(method in METHODS,err)
    grants=enum_list(data.get("grant_types",["authorization_code"]),GRANTS,err)
    check("authorization_code" in grants and data.get("response_types",["code"])==["code"],err)
    scope=valid_scope(data.get("scope") or " ".join(SCOPES))
    cid="ec_"+auth.ticket()
    secret=auth.ticket() if method!="none" else None
    t=now()
    with connection() as db,transaction(db):
        cleanup(db)
        check(scalar(db,"SELECT COUNT(*) FROM oauth_clients WHERE created>?",(t-3600,))<1500,"temporarily_unavailable",429)
        insert(db,"oauth_clients",dict(id=cid,name=name.strip(),method=method,redirects=dump(redirects),
            secret_hash=digest(secret) if secret else None,created=t,touched=t,grants=dump(grants),scopes=scope))
    out=dict(client_id=cid,client_name=name.strip(),client_id_issued_at=t,redirect_uris=redirects,
        response_types=["code"],grant_types=grants,token_endpoint_auth_method=method)
    if data.get("scope"):out["scope"]=scope
    if secret:out.update(client_secret=secret,client_secret_expires_at=0)
    return JSONResponse(out,status_code=201,headers={"Pragma":"no-cache","Cache-Control":"no-store"})

@router.post("/oauth/register")
async def dynamic_registration(request:Request):
    machine(request,"application/json",30)
    return await run_in_threadpool(register,await request.body())

def clean_id(value):
    check(isinstance(value,str) and re.fullmatch("[A-Za-z0-9_-]{40,90}",value))
    return value
def resource_scope(scope,allowed):
    words=set(allowed.split())
    if "mcp" in words:words.update(SCOPES)
    return valid_scope(scope,words|{"offline_access"})

@router.get("/oauth/authorize")
def authorize(request:Request):
    on_site(request,"auth")
    auth.rate.use("authorize:"+auth.remote(request),80)
    p=unique(request.query_params.multi_items())
    check(p.get("response_type")=="code","unsupported_response_type")
    check(p.get("response_mode","query")=="query" and not any(k in p for k in ("request","request_uri","client_secret","access_token")))
    check(p.get("code_challenge_method")=="S256" and re.fullmatch("[A-Za-z0-9_-]{43}",p.get("code_challenge","")))
    check(p.get('prompt')!="none","interaction_required")
    state=p.get("state")
    check(state is None or re.fullmatch(r"[!-~]{1,2048}",state))
    with connection() as db,transaction(db):
        client=one(db,"SELECT * FROM oauth_clients WHERE id=?",(p.get("client_id"),))
        check(client,"invalid_client")
        redirect=p.get("redirect_uri")
        check(matches(redirect,parsed(client["redirects"])),"invalid_redirect_uri")
        scope=resource_scope(p.get("scope") or "mcp",client["scopes"])
        # Older single-resource clients may omit the resource. Their grant
        # is always pinned to the default MCP host and path, never a wildcard.
        resource=audience(p.get("resource",MCP+"/mcp"))
        intent=dict(client=client["id"],redirect=redirect,resource=resource,scope=scope,
                    challenge=p["code_challenge"],state=state)
        update(db,"oauth_clients",client["id"],dict(touched=now()))
        entry=auth.ticket()
        auth.state(db,entry,"mcp_enter",auth.HOSTS["mcp"],"",dump(intent),120)
    return auth.goto(MCP+"/oauth/start?request="+entry)

def cookie_name(value):return NONCE+digest(value)[:16]

@router.get("/oauth/start")
def start(request:Request):
    on_site(request,"mcp")
    auth.rate.use("oauth-enter:"+auth.remote(request),60)
    with connection() as db:
        launched=auth.consume(db,clean_id(request.query_params.get("request")),"mcp_enter")
        flow=auth.ticket();verifier=auth.ticket()
        auth.state(db,flow,"mcp_consent",auth.HOSTS["mcp"],digest(verifier),launched["link"],FLOW_TTL)
        response=auth.launch(db,request,"/oauth/consent?request="+flow)
        auth.cookie(response,cookie_name(flow),verifier,FLOW_TTL)
        return response

def allowed_tools(db,user,scope,resource=None):
    names=Context(db,user,"mcp").allowed()
    if resource:
        suite=suite_catalog.PATHS.get(urlsplit(resource).path)
        if suite:names=[n for n in names if n.startswith(suite+".")]
    words=set(scope.split())
    return sorted(n for n in names if "mcp" in words or ("mcp.write" if TOOLS[n].write else "mcp.read") in words)
def pending(request,c,value):
    clean_id(value)
    rec=one(c.db,"SELECT * FROM auth_states WHERE hash=? AND kind='mcp_consent' AND expires>?",(digest(value),now()))
    require(rec and hmac.compare_digest(rec["target"],digest(request.cookies.get(cookie_name(value),""))),
            "本次授权已失效，请回到客户端重新发起",400)
    p=parsed(rec["link"])
    client=found(one(c.db,"SELECT * FROM oauth_clients WHERE id=?",(p["client"],)))
    require(matches(p["redirect"],parsed(client["redirects"])),"回调地址已变更，请重新连接",400)
    return rec,p,client

@router.get("/api/oauth/consent")
def preview(request:Request):
    on_site(request,"mcp")
    with connection() as db:
        c=auth.web(db,request)
        rec,p,client=pending(request,c,request.query_params.get("request"))
        return dict(name=client["name"],client_id=client["id"],callback=p["redirect"],kind=callback_type(p["redirect"]),
            scope=p["scope"],resource=p["resource"],expires=rec["expires"],
            duration=GRANT_TTL if can_refresh(client,p["scope"]) else ACCESS_TTL,
            tools=[dict(name=n,description=TOOLS[n].description,write=TOOLS[n].write)
                   for n in allowed_tools(db,c.user,p["scope"],p["resource"])])

class Consent(Model):
    request:Identifier
    approve:bool=Field(strict=True)
    tools:list[Annotated[str,Field(pattern=r"^[A-Za-z0-9_.-]{1,100}$")]]=Field(default_factory=list,max_length=300)

@router.post("/api/oauth/consent")
def confirm(request:Request,data:Consent):
    on_site(request,"mcp")
    with connection() as db:
        c=auth.web(db,request,mutate=True)
        auth.rate.use("consent:"+c.uid,30)
        with transaction(db):
            rec,p,client=pending(request,c,data.request)
            c.user=found(one(db,"SELECT * FROM users WHERE id=? AND active=1",(c.uid,)))
            reply={"iss":ISSUER}
            if p["state"] is not None:reply["state"]=p["state"]
            if not data.approve:
                reply["error"]="access_denied"
                audit(c,"oauth.deny",target=client["id"])
            else:
                selected=set(data.tools)
                require(selected and selected<=set(allowed_tools(db,c.user,p["scope"],p["resource"])),"请选择可用的工具，必要时刷新授权页",422)
                code=auth.ticket()
                record={k:p[k] for k in ("client","redirect","resource","scope","challenge")}
                insert(db,"oauth_codes",dict(record,hash=digest(code),uid=c.uid,tools=dump(sorted(selected)),expires=now()+CODE_TTL))
                reply["code"]=code
                audit(c,"oauth.consent",target=client["id"])
            db.execute("DELETE FROM auth_states WHERE hash=?",(rec["hash"],))
            url=p["redirect"]+("&" if "?" in p["redirect"] else "?")+urlencode(reply)
            resp=JSONResponse(dict(redirect=url),headers={"Cache-Control":"no-store","Pragma":"no-cache"})
            auth.cookie(resp,cookie_name(data.request),"",0)
            return resp

def can_refresh(client,scope):
    return "refresh_token" in parsed(client["grants"])
def authenticate(db,p,header):
    cid=p.get("client_id")
    secret=p.get("client_secret")
    if header:
        check(header.lower().startswith("basic ") and secret is None and len(header)<1024,"invalid_client",401)
        try:
            raw=base64.b64decode(header.split(" ",1)[1],validate=True).decode("utf8")
            value,secret=map(unquote_plus,raw.split(":",1))
        except (ValueError,UnicodeError,binascii.Error):raise OAuthProblem("invalid_client",401) from None
        check(cid is None or value==cid,"invalid_client",401)
        cid=value
        method="client_secret_basic"
    elif secret:method="client_secret_post"
    else:method="none"
    check(isinstance(cid,str) and len(cid)<=100,"invalid_client",401)
    client=one(db,"SELECT * FROM oauth_clients WHERE id=?",(cid,))
    check(client and client["method"]==method,"invalid_client",401)
    if method!="none":
        check(secret and hmac.compare_digest(client["secret_hash"],digest(secret)),"invalid_client",401)
    return client

def deny_replay(db,gid,action):
    row=one(db,"SELECT u.* FROM tokens t JOIN users u ON t.uid=u.id WHERE t.id=? AND t.revoked IS NULL",(gid,))
    if row:
        db.execute("UPDATE tokens SET revoked=? WHERE id=? AND revoked IS NULL",(now(),gid))
        audit(Context(db,row,"oauth",gid),action,target=gid)

def lookup(db,p,client):
    cid=client["id"]
    err="invalid_grant"
    grant=p.get("grant_type")
    check(grant in GRANTS,"unsupported_grant_type")
    check(grant in parsed(client["grants"]),"unauthorized_client")
    if grant=="authorization_code":
        check(re.fullmatch(r"[a-zA-Z0-9._~-]{43,128}",p.get("code_verifier","")),err)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(p["code_verifier"].encode()).digest()).decode().rstrip("=")
        g=one(db,"SELECT * FROM oauth_codes WHERE hash=? AND client=? AND expires>?",(digest(p.get("code","")),cid,now()))
        check(g and p.get("redirect_uri")==g["redirect"] and hmac.compare_digest(g["challenge"],challenge),err)
        check(matches(g["redirect"],parsed(client["redirects"])),err)
    else:
        g=one(db,"""SELECT r.hash,r.grant_id,r.used,g.scope,g.resource,g.valid_until,
            t.uid,t.scopes AS tools FROM oauth_refresh r JOIN oauth_grants g ON r.grant_id=g.id
            JOIN tokens t ON t.id=g.id WHERE r.hash=? AND g.client=? AND t.revoked IS NULL AND g.valid_until>?""",
            (digest(p.get("refresh_token","")),cid,now()))
        check(g,err)
    if "resource" in p:check(audience(p["resource"])==g["resource"],"invalid_target")
    if p.get("scope"):check(valid_scope(p["scope"])==g["scope"],"invalid_scope")
    return g

def issue(db,client,g,user):
    t=now()
    uid=user["id"]
    fresh="grant_id" not in g
    rollover=can_refresh(client,g["scope"])
    lifetime=GRANT_TTL if rollover else ACCESS_TTL
    until=t+lifetime if fresh else g["valid_until"]
    expiry=min(t+ACCESS_TTL,until)
    check(expiry>t,"invalid_grant")
    selected=sorted(set(parsed(g["tools"])) & set(allowed_tools(db,user,g["scope"],g["resource"])))
    check(selected,"invalid_grant")
    value="ed_oa_"+auth.ticket()
    fields=dict(digest=digest(value),prefix=value[:12],scopes=dump(selected),expires=expiry)
    if fresh:
        count=scalar(db,"""SELECT COUNT(*) FROM tokens t LEFT JOIN oauth_grants g ON t.id=g.id
              WHERE t.uid=? AND t.revoked IS NULL AND COALESCE(g.valid_until,t.expires)>?""",(uid,t))
        check(count<32,"access_denied")
        gid=key("oa_")
        insert(db,"tokens",dict(fields,id=gid,uid=uid,label=client["name"],created=t))
        insert(db,"oauth_grants",dict(id=gid,client=client["id"],resource=g["resource"],scope=g["scope"],
                                        issued=t,valid_until=until))
        db.execute("UPDATE oauth_codes SET redeemed=? WHERE hash=?",(gid,g["hash"]))
    else:
        gid=g["grant_id"]
        update(db,"tokens",gid,fields)
        db.execute("UPDATE oauth_refresh SET used=? WHERE hash=?",(t,g["hash"]))
    data=dict(access_token=value,token_type="Bearer",expires_in=expiry-t,scope=g["scope"])
    if rollover:
        refresh="er_"+auth.ticket()
        insert(db,"oauth_refresh",dict(hash=digest(refresh),grant_id=gid,created=t))
        data["refresh_token"]=refresh
    audit(Context(db,user,"oauth",gid),"oauth.issue" if fresh else "oauth.refresh",target=gid)
    return data

def exchange(raw,header):
    p=form(raw)
    with connection() as db:
        client=authenticate(db,p,header)
        g=lookup(db,p,client)
        user=one(db,"SELECT * FROM users WHERE id=? AND active=1",(g["uid"],))
        check(user,"invalid_grant")
        # Contact the identity provider outside the write transaction.
        try:auth.renew_membership(db,user)
        except Problem as e:
            if e.status==403:raise OAuthProblem("invalid_grant") from None
            raise OAuthProblem("temporarily_unavailable",503) from None
        replay=False
        with transaction(db):
            g=lookup(db,p,client)
            user=one(db,"SELECT * FROM users WHERE id=? AND active=1",(g["uid"],))
            check(user,"invalid_grant")
            # Commit a detected replay revocation before returning the error.
            if g.get("redeemed") or g.get("used"):
                replay=True
                deny_replay(db,g.get("redeemed") or g["grant_id"],"oauth.replay")
            else:data=issue(db,client,g,user)
        check(not replay,"invalid_grant")
        return JSONResponse(data,headers={"Cache-Control":"no-store","Pragma":"no-cache"})

def revoke(raw,header):
    p=form(raw)
    check(p.get("token"))
    with connection() as db,transaction(db):
        client=authenticate(db,p,header)
        hashed=digest(p["token"])
        gid=scalar(db,"""SELECT g.id FROM oauth_grants g JOIN tokens t ON t.id=g.id
            WHERE g.client=? AND (t.digest=? OR g.id=(SELECT grant_id FROM oauth_refresh WHERE hash=?))""",
                   (client["id"],hashed,hashed))
        if gid:deny_replay(db,gid,"oauth.revoke")
    return Response(status_code=200,headers={"Cache-Control":"no-store"})

@router.post("/oauth/token")
@router.post("/oauth/revoke")
async def machine_post(request:Request):
    machine(request,"application/x-www-form-urlencoded",240)
    check(len(request.headers.getlist("authorization"))<=1)
    handler=revoke if request.url.path.endswith("/revoke") else exchange
    return await run_in_threadpool(handler,await request.body(),request.headers.get("authorization",""))
