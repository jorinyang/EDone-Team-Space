"""Check the public routing contract with isolated credentials and no third-party services."""
import json
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from conftest import C
from server.app import app
from server import access, auth, discovery, protocol
from bridge import edone_bridge as bridge

def api(c,scopes=None):
    issued=access.issue(c,"隔离演练",scopes,1)
    client=TestClient(app,base_url="https://mcp.team.example.test",follow_redirects=False)
    client.headers.update({"Authorization":"Bearer "+issued["token"]})
    return client,issued

def rpc(client,method,params=None,full=False,reqid=None,notify=False,host='mcp'):
    message=dict(jsonrpc="2.0",method=method,params=params or {})
    if not notify:message["id"]=4
    h={"Idempotency-Key":reqid} if reqid else {}
    return client.post("https://"+host+".team.example.test/mcp"+("/full" if full else ""),json=message,headers=h)

def call_route(client,route,args=None,**flags):
    response=rpc(client,"tools/call",dict(name=route,arguments=args if args is not None else {}),**flags)
    assert response.status_code==200
    return response.json()["result"]

def ok(client,route,args=None,**flags):
    v=call_route(client,route,args,**flags)
    assert not v.get("isError"),v
    return v['structuredContent']

@pytest.mark.parametrize("member", [0, 1])
def test_rpc_throttle_is_enforced_in_each_isolated_run(users, member):
    # TestClient uses the same remote address even for different test databases.
    client, _ = api(users[member])
    for _ in range(899):
        auth.rate.use("rpc:testclient", 900)
    assert rpc(client, "initialize").status_code == 200
    assert rpc(client, "initialize").status_code == 429

def test_lazy_startup_bytes_pagination_and_full_compatibility(users):
    admin,alice,bob=users
    m,_=api(admin)
    default=rpc(m,'tools/list')
    native=rpc(m,'tools/list',full=True)
    assert len(default.content)*10 < len(native.content)
    assert rpc(m,'tools/list',host='api').json()==default.json()
    assert rpc(m,'tools/list',host='api',full=True).json()==native.json()
    assert rpc(m,'tools/list',host='work').status_code==404
    assert 'edone.catalog' in rpc(m,'initialize').json()['result']['instructions']
    assert 'edone.catalog' not in rpc(m,'initialize',full=True).json()['result']['instructions']
    routes=default.json()["result"]["tools"]
    assert {r['name'] for r in routes}=={"edone.catalog","edone.describe","edone.read","edone.write"}
    for entry in routes:
        Draft202012Validator.check_schema(entry['inputSchema'])
        assert entry['annotations']['readOnlyHint']==(entry['name']!="edone.write")
    names=[x["name"] for x in native.json()["result"]["tools"]]
    assert "workflow.review" not in names and len(names)==sum(not t.web_only for t in C.TOOLS.values())
    assert all(n not in default.text for n in names if n!="kb.search")
    seen=[];offset=0
    while offset is not None:
        tiny=ok(m,'edone.catalog',dict(limit=9,offset=offset))
        assert tiny['total']==len(names) and sum(tiny["groups"].values())==len(names)
        for item in tiny["items"]:
            assert set(item)=={"name","description","write"} and item["description"]
            seen.append(item['name'])
        offset=tiny['next']
    assert seen==names
    assert {x['name'] for x in ok(m,'edone.catalog',dict(q="听记",group="minutes"))["items"]}=={
        "minutes.list","minutes.read","minutes.publish","minutes.withdraw"}
    assert ok(m,'edone.catalog',dict(q="minutes.publish"))["items"][0]["name"]=="minutes.publish"
    assert ok(m,'edone.catalog',dict(q="想要看团队会议纪要"))["items"]
    assert not ok(m,'edone.catalog',dict(group="unrelated"))["items"]
    assert all(not t['write'] for t in ok(m,'edone.catalog',dict(mode='read',limit=100))['items'])
    for a in [dict(limit=True),dict(limit=0),dict(q=["fake"]),dict(offset=-1),dict(group=42),dict(mode="web"),dict(extra="")]:
        assert call_route(m,'edone.catalog',a)["isError"]

def test_load_and_validate_every_single_definition(users):
    admin=users[0]
    m,_=api(admin)
    for t in C.TOOLS.values():
        if t.web_only:continue
        selected=ok(m,'edone.describe',dict(name=t.name))
        assert selected["name"]==t.name
        assert selected['inputSchema']==t.schema
        assert selected['invoke']==("edone.write" if t.write else "edone.read")
        assert selected['schema_id']==discovery.schema_id(t)
        Draft202012Validator(t.schema).validate(selected["example"])
        t.validator(selected["example"])
    assert call_route(m,'edone.describe',dict(name="workflow.review"))['isError']
    assert call_route(m,'edone.describe',dict(name="edone.write"))['isError']
    assert call_route(m,'edone.describe',dict(name=["kb.search"]))['isError']
    assert call_route(m,'edone.describe',dict(name="project.get",arguments={}))['isError']

def test_write_classification_and_revocation(users,monkeypatch):
    admin,alice,bob=users
    a,token=api(alice,["session.register","session.list"])
    b,_=api(bob,["session.list"])
    ids=lambda client: {x["name"] for x in rpc(client,'tools/list').json()['result']['tools']}
    assert 'edone.write' not in ids(b)
    assert ok(b,'edone.catalog')["total"]==1
    assert call_route(b,'edone.describe',dict(name='session.register'))==call_route(b,'edone.describe',dict(name='not.allowed'))
    detail=ok(a,'edone.describe',dict(name="session.register"))
    args=dict(name="session.register",schema_id=detail['schema_id'],arguments=dict(mode='handoff',agent='Codex',device='笔记本',title='示例登记',body='待处理事项'))
    assert call_route(a,'edone.read',args)['isError']
    assert call_route(b,'edone.write',args)['isError']
    assert call_route(a,'edone.write',dict(args,name='edone.write'))['isError']
    assert call_route(a,'edone.write',dict(args,schema_id="0"*16))['isError']
    assert call_route(a,'edone.write',dict(args,extra=True))['isError']
    assert call_route(a,'edone.write',dict(args,arguments={"foo":0}))['isError']
    assert call_route(a,'session.register',args["arguments"])['isError']
    assert rpc(a,'tools/call',dict(name='edone.write',arguments=args),notify=True).status_code==202
    assert C.scalar(admin.db,"SELECT count(*) FROM sessions")==0
    with monkeypatch.context() as mp:
        mp.setattr(C.TOOLS['session.register'],'description','工具定义已修改')
        assert call_route(a,"edone.write",args)['isError']
        assert C.scalar(admin.db,"SELECT count(*) FROM sessions")==0
    sid=ok(a,"edone.write",args,reqid="repeat-1234")
    assert ok(a,"edone.write",args,reqid="repeat-1234")==sid
    assert C.scalar(admin.db,"SELECT count(*) FROM sessions")==1
    assert C.scalar(admin.db,"SELECT count(*) FROM audit WHERE action='session.register' AND result='ok'")==1
    assert not C.scalar(admin.db,"SELECT count(*) FROM audit WHERE target='待处理事项'")
    access.manage(admin,alice.uid,access.SetUser(role="member",active=True,grants={"session.register":False}))
    assert 'edone.write' not in ids(a)
    assert 'session.register' not in str(ok(a,"edone.catalog"))
    assert call_route(a,"edone.write",args,reqid="repeat-1234")['isError']
    assert call_route(a,"session.register",args["arguments"],full=True)['isError']
    access.revoke_token(alice,token["id"])
    assert rpc(a,'tools/list').status_code==401 and rpc(a,'tools/list',full=True).status_code==401

def test_web_fetches_one_definition_and_read_permissions_apply(users):
    admin,alice,bob=users
    m=TestClient(app,base_url="https://mcp.team.example.test")
    s=auth.open_login(alice.db,alice.uid,'mcp.team.example.test','review',C.now()+60)
    m.cookies.set(auth.COOKIE,s,domain="mcp.team.example.test",path='/')
    listings=m.get('/api/registry?summary=1').json()["items"]
    assert listings and not any("schema" in t for t in listings)
    d=m.get('/api/registry/kb.search').json()
    assert d['inputSchema'] and d['name']=='kb.search' and d['example']['mode']=='fast'
    assert m.get('/api/registry/project.create').status_code==403
    access.manage(admin,alice.uid,access.SetUser(role="member",active=True,grants={"kb.search":False}))
    assert m.get('/api/registry/kb.search').status_code==403

def test_bridge_uses_only_the_selected_schema_and_exposes_no_local_writes(users):
    admin,author,_=users
    http,_=api(author,['minutes.list'])
    class Endpoint(bridge.Client):
        def __init__(self):
            super().__init__()
            self.ops=[]
        def post(self,msg):
            if msg["method"]=="tools/call":self.ops.append(msg["params"]["name"])
            reply=http.post(self.path,json=msg)
            return None if reply.status_code==202 else reply.json()
    c=Endpoint()
    assert not c.call('minutes.list')['total']
    assert not c.call('minutes.list')['total']
    assert c.ops==['edone.describe','edone.read','edone.read']
    for path in ('/mcp','/mcp/full'):
        c.path=path
        result=bridge.proxy(c,bridge.request("tools/list"),target="s_"+"f"*20,meetings=bridge.LocalMinutes())
        assert not any(t['name'].startswith("edone.minutes.") or t['name']=="edone.sync" for t in result["result"]["tools"])
        assert not c.call('minutes.list')['total']
