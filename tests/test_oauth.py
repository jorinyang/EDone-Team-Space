"""Isolated protocol tests. The callback URLs are data and are never opened."""
from conftest import *
from server.app import app,auth,oauth
from fastapi.testclient import TestClient
from urllib.parse import parse_qs,urlsplit,urlencode
from base64 import b64encode,urlsafe_b64encode
from hashlib import sha256
import secrets,json

M=oauth.MCP
AS=oauth.ISSUER
RETURN="http://127.0.0.1:48372/mcp/oauth/callback/demo"
RPC=dict(jsonrpc="2.0",id=1,method="tools/list")
def client():
    return TestClient(app,base_url=AS,follow_redirects=False)
def login(b,c):
    value=auth.open_login(c.db,c.uid,auth.HOSTS["mcp"],"test_"+c.uid,C.now()+3600)
    b.cookies.set(auth.COOKIE,value,domain=auth.HOSTS["mcp"],path="/")
    return {"Origin":M,"X-EDone-CSRF":b.get(M+"/api/me").json()["csrf"]}
def register(b,method="none",callback=RETURN,**opts):
    req=dict(client_name="工作台 · 测试",redirect_uris=[callback],token_endpoint_auth_method=method,
             grant_types=list(oauth.GRANTS),response_types=["code"])
    r=b.post("/oauth/register",json={**req,**opts})
    assert r.status_code==201 and r.headers["cache-control"]=="no-store"
    d=r.json()
    assert bool(d.get("client_secret"))==(method!="none")
    return d
def authn(d):
    i=d["client_id"];method=d["token_endpoint_auth_method"]
    if method=="none":return {"client_id":i},{}
    if method=="client_secret_post":return {"client_id":i,"client_secret":d["client_secret"]},{}
    return {},{"Authorization":"Basic "+b64encode((i+":"+d["client_secret"]).encode()).decode()}
def verifier():
    v=secrets.token_urlsafe(64)
    return v,urlsafe_b64encode(sha256(v.encode()).digest()).decode().rstrip("=")
def query(d,**changes):
    v,challenge=verifier()
    req=dict(response_type="code",client_id=d["client_id"],redirect_uri=d["redirect_uris"][0],
             code_challenge=challenge,code_challenge_method="S256",resource=M+"/mcp",state="app+test/123=",scope="mcp")
    return v,{**req,**changes}
def advance(b,p):
    r=b.get("/oauth/authorize",params=p)
    assert r.status_code==303 and r.headers["location"].startswith(M+"/oauth/start?request=")
    url=r.headers["location"]
    go=b.get(url)
    assert go.status_code==303 and "Secure" in go.headers["set-cookie"]
    return go.headers["location"]
def intent(b,p):
    url=advance(b,p)
    assert url.startswith(M+"/oauth/consent?request=")
    value=parse_qs(urlsplit(url).query)["request"][0]
    r=b.get(M+"/api/oauth/consent",params={"request":value})
    assert r.status_code==200
    return value,r.json()
def consent(b,h,d,tools=None,**changes):
    v,p=query(d,**changes)
    value,info=intent(b,p)
    assert info["name"]==d["client_name"] and info["callback"]==p["redirect_uri"]
    assert all(t["name"]!="case.exhibit" for t in info["tools"])
    data=dict(request=value,tools=tools or ["session.list"],approve=True)
    reply=b.post(M+"/api/oauth/consent",headers=h,json=data)
    assert reply.status_code==200
    r=urlsplit(reply.json()["redirect"])
    back=parse_qs(r.query)
    assert back["iss"]==[AS] and back["state"]==[p["state"]]
    assert b.post(M+"/api/oauth/consent",headers=h,json=data).status_code==400
    return dict(grant_type="authorization_code",code=back["code"][0],code_verifier=v,
                redirect_uri=p["redirect_uri"],resource=p["resource"])
def exchange(b,d,data,action="token"):
    values,headers=authn(d)
    return b.post("/oauth/"+action,headers=headers,data={**values,**data})
def bearer(token):return {"Authorization":"Bearer "+token}
def rpc(b,token,path=M+"/mcp",msg=RPC):return b.post(path,json=msg,headers=bearer(token))
def grant(b,c,method="none",**kwargs):
    h=login(b,c)
    d=register(b,method)
    body=consent(b,h,d,**kwargs)
    r=exchange(b,d,body)
    assert r.status_code==200 and r.headers["cache-control"]=="no-store"
    return d,h,body,r.json()

def test_oauth_discovery(users):
    b=client()
    for host in (M,"https://"+auth.HOSTS["api"]):
        for path in ("/mcp","/mcp/full"):
            for res in (b.post(host+path,json=RPC),b.get(host+path),b.head(host+path)):
                assert res.status_code==401
                assert res.headers["www-authenticate"]=='Bearer resource_metadata="'+host+oauth.PROTECTED+path+'", scope="mcp"'
            resource=b.get(host+oauth.PROTECTED+path).json()
            assert resource["resource"]==host+path and resource["authorization_servers"]==[AS]
            assert "offline_access" not in resource["scopes_supported"]
        assert b.get(host+oauth.PROTECTED).json()["resource"]==host+"/mcp"
    assert b.get(AS+oauth.PROTECTED).status_code==404
    assert b.post(M+"/oauth/register",json={}).status_code==404
    meta=b.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"]==AS and meta["code_challenge_methods_supported"]==["S256"]
    assert meta["registration_endpoint"]==AS+"/oauth/register"
    assert meta["token_endpoint"]==AS+"/oauth/token"

@pytest.mark.parametrize("method",list(oauth.METHODS))
def test_oauth_grant_and_rotation(users,method):
    b=client();c=users[1]
    d,h,body,t=grant(b,c,method)
    assert t["scope"]=="mcp" and t["token_type"]=="Bearer" and t["expires_in"]==3600
    access=t["access_token"]
    assert b.get(M+"/mcp",headers=bearer(access)).status_code==405
    r=rpc(b,access)
    assert {x["name"] for x in r.json()["result"]["tools"]}=={"edone.catalog","edone.describe","edone.read"}
    for path in (M+"/mcp/full","https://"+auth.HOSTS["api"]+"/mcp","https://"+auth.HOSTS["api"]+"/api/tools/session.list"):
        assert rpc(b,access,path).status_code==401
    forbidden=rpc(b,access,msg={**RPC,"method":"tools/call","params":dict(name="edone.describe",arguments=dict(name="session.register"))})
    assert forbidden.json()["result"]["isError"]
    row=b.get(M+"/api/tokens").json()["items"][0]
    assert row["oauth_client"]==d["client_id"] and row["scopes"]==["session.list"]
    assert row["expires"]>row["access_expires"]
    assert b.post(M+"/api/tokens/"+row["id"]+"/rotate",json={},headers=h).status_code==409
    text="\n".join(c.db.iterdump())
    for secret in (body["code"],body["code_verifier"],access,t["refresh_token"],d.get("client_secret")):
        assert not secret or secret not in text
    refresh=dict(grant_type="refresh_token",refresh_token=t["refresh_token"],resource=M+"/mcp")
    next_pair=exchange(b,d,refresh).json()
    assert next_pair["refresh_token"]!=refresh["refresh_token"]
    assert rpc(b,access).status_code==401 and rpc(b,next_pair["access_token"]).status_code==200
    assert exchange(b,d,refresh).json()["error"]=="invalid_grant"
    assert rpc(b,next_pair["access_token"]).status_code==401
    assert exchange(b,d,dict(refresh,refresh_token=next_pair["refresh_token"])).status_code==400

def test_fresh_ding_login_and_decline(users,monkeypatch):
    b=client()
    d=register(b)
    v,p=query(d)
    next_url=advance(b,p)
    assert next_url.startswith(AS+"/start?")
    dingtalk=urlsplit(b.get(next_url).headers["location"])
    assert dingtalk.hostname=="login.dingtalk.com"
    state=parse_qs(dingtalk.query)["state"][0]
    monkeypatch.setattr(auth,"exchange_code",lambda code:dict(userid="d1",name="测试"))
    callback=b.get("/callback",params=dict(state=state,code="test"))
    target=b.get(callback.headers["location"]).headers["location"]
    value=parse_qs(urlsplit(target).query)["request"][0]
    assert b.get(M+"/api/oauth/consent",params=dict(request=value)).status_code==200
    h={"Origin":M,"X-EDone-CSRF":b.get(M+"/api/me").json()["csrf"]}
    other=client();login(other,users[1])
    assert other.get(M+"/api/oauth/consent",params=dict(request=value)).status_code==400
    data=dict(request=value,approve=False)
    assert b.post(M+"/api/oauth/consent",json=data).status_code==403
    assert b.post(M+"/api/oauth/consent",headers=h,json=dict(data,approve=True,tools=["case.exhibit"])).status_code==422
    denied=b.post(M+"/api/oauth/consent",headers=h,json=data).json()
    args=parse_qs(urlsplit(denied["redirect"]).query)
    assert args==dict(error=["access_denied"],state=[p["state"]],iss=[AS])
    assert C.scalar(users[0].db,"SELECT COUNT(*) FROM oauth_codes")==0

def test_invalid_callbacks_scopes_and_verifier(users,monkeypatch):
    c=users[1]
    b=client();h=login(b,c)
    for uri in ("https://example.invalid/authorize","http://127.0.0.1.example.com:3456/cb",
                "http://localhost:7732/#x","http://localhost:7060/@x?state=x","http://localhost:7070\\@other.test/",
                "http://0.0.0.0:7620/a","http://localhost:3301?co%64e=x","data:text/html,test"):
        assert b.post("/oauth/register",json=dict(redirect_uris=[uri])).json()["error"]=="invalid_redirect_uri"
    uri="https://trusted.example.test/mcp/callback"
    monkeypatch.setattr(oauth,"CALLBACKS",{uri})
    cloud=register(b,callback=uri)
    assert b.get("/oauth/authorize",params=query(cloud,redirect_uri=uri+"/more")[1]).status_code==400
    assert intent(b,query(cloud)[1])[1]["kind"]=="https"
    d=register(b,scope="mcp.read")
    for changes in (dict(redirect_uri=RETURN+"/other"),dict(scope="mcp"),dict(scope="mcp.write"),
            dict(code_challenge_method="plain"),dict(resource="https://other.test/mcp"),dict(code_challenge="123")):
        opt={"scope":"mcp.read",**changes}
        r=b.get("/oauth/authorize",params=query(d,**opt)[1])
        assert r.status_code==400 and "location" not in r.headers
    v,p=query(d,scope="mcp.read")
    assert b.get("/oauth/authorize?"+urlencode(p)+"&state=duplicate").status_code==400
    val,info=intent(b,p)
    assert info["tools"] and not any(t["write"] for t in info["tools"])
    args=dict(approve=True,request=val,tools=["session.register"])
    assert b.post(M+"/api/oauth/consent",headers=h,json=args).status_code==422
    body=consent(b,h,d,scope="mcp.read",redirect_uri=RETURN.replace("48372","48371"))
    for mod in (dict(code_verifier=verifier()[0]),dict(redirect_uri=RETURN),dict(resource=M+"/mcp/full"),dict(scope="mcp")):
        assert exchange(b,d,{**body,**mod}).status_code==400
    response=exchange(b,d,body).json()
    assert rpc(b,response["access_token"]).status_code==200
    assert exchange(b,d,body).status_code==400
    assert rpc(b,response["access_token"]).status_code==401

def test_revocation_and_account_disable(users):
    owner,c,_=users
    b=client()
    d,h,_,t=grant(b,c,tools=["session.list","session.register"],resource=M+"/mcp/full")
    assert rpc(b,t["access_token"]).status_code==401
    assert rpc(b,t["access_token"],M+"/mcp/full").status_code==200
    assert exchange(b,d,dict(token=t["refresh_token"]),"revoke").status_code==200
    assert exchange(b,d,dict(token="unknown"),"revoke").status_code==200
    assert rpc(b,t["access_token"],M+"/mcp/full").status_code==401
    d,h,_,t=grant(b,c)
    row=b.get(M+"/api/tokens").json()["items"][0]
    assert b.post(M+"/api/tokens/"+row["id"]+"/revoke",headers=h,json={}).status_code==200
    assert exchange(b,d,dict(grant_type="refresh_token",refresh_token=t["refresh_token"])).status_code==400
    d,h,_,t=grant(b,c)
    a=client();adm=login(a,owner)
    for active in (False,True):
        assert a.post(M+"/api/members/"+c.uid,headers=adm,json=dict(active=active,role="member",grants={})).status_code==200
        assert rpc(b,t["access_token"]).status_code==401
        assert exchange(b,d,dict(grant_type="refresh_token",refresh_token=t["refresh_token"])).status_code==400

def test_code_only_client_and_expiry(users):
    c=users[0]
    b=client();h=login(b,c)
    d=register(b,"client_secret_basic",grant_types=["authorization_code"])
    body=consent(b,h,d,scope="mcp.read")
    failed=b.post(AS+"/oauth/token",data=dict(body,client_id=d["client_id"]))
    assert failed.status_code==401 and failed.json()["error"]=="invalid_client"
    t=exchange(b,d,body).json()
    assert "refresh_token" not in t
    c.db.execute("UPDATE tokens SET expires=0")
    assert rpc(b,t["access_token"]).status_code==401
    body=consent(b,h,d,scope="mcp.read")
    c.db.execute("UPDATE oauth_codes SET expires=0")
    assert exchange(b,d,body).status_code==400
    oauth.cleanup(c.db)
    assert C.scalar(c.db,"SELECT COUNT(*) FROM oauth_codes")==0

def test_sdk_oauth_automatic_discovery(users):
    mcp=pytest.importorskip("mcp")
    import asyncio,httpx
    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import OAuthClientMetadata
    from mcp.client.streamable_http import streamable_http_client
    class Storage:
        tokens=None
        client_info=None
        async def get_tokens(self):return self.tokens
        async def set_tokens(self,tokens):self.tokens=tokens
        async def get_client_info(self):return self.client_info
        async def set_client_info(self,info):self.client_info=info
    b=client();h=login(b,users[1]);callback={}
    async def redirect(url):
        assert url.startswith(AS+"/oauth/authorize?")
        target=b.get(url)
        entered=b.get(target.headers["location"])
        value=parse_qs(urlsplit(entered.headers["location"]).query)["request"][0]
        review=b.get(M+"/api/oauth/consent",params=dict(request=value)).json()
        assert review["resource"]==M+"/mcp"
        answer=b.post(M+"/api/oauth/consent",headers=h,
            json=dict(request=value,approve=True,tools=["session.list","session.register"]))
        callback.update(parse_qs(urlsplit(answer.json()["redirect"]).query))
    async def receive():return callback["code"][0],callback["state"][0]
    async def run():
        storage=Storage()
        metadata=OAuthClientMetadata(redirect_uris=[RETURN],client_name="EDone SDK",
            token_endpoint_auth_method="none",grant_types=["authorization_code","refresh_token"],response_types=["code"])
        provider=OAuthClientProvider(server_url=M+"/mcp",client_metadata=metadata,
            storage=storage,redirect_handler=redirect,callback_handler=receive)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),auth=provider) as http:
            async with streamable_http_client(M+"/mcp",http_client=http) as (read,write,_):
                async with mcp.ClientSession(read,write) as session:
                    assert (await session.initialize()).serverInfo.name=="edone"
                    assert {x.name for x in (await session.list_tools()).tools}=={
                        "edone.read","edone.write","edone.catalog","edone.describe"}
                    info=await session.call_tool("edone.describe",{"name":"session.list"})
                    assert info.structuredContent["invoke"]=="edone.read"
                    result=await session.call_tool("edone.read",dict(name="session.list",
                        schema_id=info.structuredContent["schema_id"],arguments={}))
                    assert result.structuredContent["total"]==0
                    assert storage.tokens and storage.tokens.refresh_token
    asyncio.run(asyncio.wait_for(run(),timeout=20))

def test_bridge_loopback_and_parallel_refresh(users,tmp_path,monkeypatch):
    from bridge import edone_login as native
    from bridge import edone_bridge as bridge
    import concurrent.futures,http.client,os
    monkeypatch.setenv("EDONE_LOGIN_DIR",str(tmp_path/"vault"))
    hclient=client()
    h=login(hclient,users[1])
    events=[]
    def transport(host,path,*,form=None,body=None,timeout=None):
        # Keep every external request in the isolated ASGI app.
        url="https://"+host+path
        if form is not None:
            res=hclient.post(url,data=form)
            events.append(form.get("grant_type","revocation"))
        elif body is not None:res=hclient.post(url,json=body)
        else:res=hclient.get(url)
        return res.status_code,res.json() if res.content else {},res.headers.get("www-authenticate","")
    monkeypatch.setattr(native,"send",transport)
    previous=[]
    def start(url):
        go=hclient.get(url)
        entered=hclient.get(go.headers["location"])
        value=parse_qs(urlsplit(entered.headers["location"]).query)["request"][0]
        req=hclient.post(M+"/api/oauth/consent",headers=h,json=dict(request=value,approve=True,tools=["session.list"]))
        link=urlsplit(req.json()["redirect"])
        assert link.hostname=="127.0.0.1"
        def handle():
            for invalid in (True,False):
                con=http.client.HTTPConnection("127.0.0.1",link.port,timeout=3)
                con.request("GET",link.path+"?"+link.query+("&state=bad" if invalid else ""))
                r=con.getresponse()
                previous.append((r.status,b"code=" not in r.read()))
                con.close()
        work.append(pool.submit(handle))
    work=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        v=native.Vault("workbuddy")
        assert not v.status()["configured"]
        assert native.login(v,open_page=start)["authorized"]
        work.pop().result(timeout=4)
        assert previous==[(400,True),(200,True)]
        secret=bridge.token(v)
        assert rpc(hclient,secret).status_code==200
        assert secret not in str(v.status())
        if os.name=="nt":assert secret.encode() not in v.file.read_bytes()
        else:assert v.file.stat().st_mode&0o077==0
        with pytest.raises(native.LoginError):native.Vault("qwen").access()
        with pytest.raises(native.LoginError):native.Vault("workbuddy",True).access()
        with v.locked():v.write(dict(v.read(),expires=1))
        values=list(pool.map(lambda _:native.Vault("workbuddy").access(),range(4)))
        assert len(set(values))==1 and values[0]!=secret and events.count("refresh_token")==1
        assert rpc(hclient,secret).status_code==401 and rpc(hclient,values[0]).status_code==200
        assert v.logout()["revoked"] and not v.file.exists()
        assert rpc(hclient,values[0]).status_code==401
    with pytest.raises(native.LoginError):native.Vault("../else")
    with pytest.raises(bridge.BridgeError):bridge.main(["sync","--oauth","--a2a","--target","s_"+"a"*20])


@pytest.mark.parametrize("suite", ["contest", "catering"])
def test_suite_discovery_consent_and_isolated_audience(users, suite):
    _, c, _ = users
    path = "/mcp/" + suite
    resource = M + path
    b = client()
    response = b.post(resource, json=RPC)
    assert response.status_code == 401
    metadata = M + oauth.PROTECTED + path
    assert metadata in response.headers["www-authenticate"]
    assert b.get(metadata).json()["resource"] == resource
    h = login(b, c)
    registered = register(b, "none")
    _, p = query(registered, resource=resource)
    request, info = intent(b, p)
    assert info["tools"] and all(t["name"].startswith(suite + ".") for t in info["tools"])
    bad = b.post(M+"/api/oauth/consent", headers=h, json=dict(request=request, tools=["session.list"], approve=True))
    assert bad.status_code == 422
    _, _, _, token = grant(b, c, resource=resource, tools=[suite+".catalog"])
    secret = token["access_token"]
    assert [t["name"] for t in rpc(b, secret, resource).json()["result"]["tools"]] == [suite + ".catalog"]
    assert rpc(b, secret).status_code == 401
    assert rpc(b, secret, M+"/mcp/"+("contest" if suite=="catering" else "catering")).status_code == 401
