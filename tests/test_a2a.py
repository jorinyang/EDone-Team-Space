"""Run the optional SDK round trip with a2a-sdk installed. Never uses the live tenant."""
import asyncio,json,pytest
from fastapi.testclient import TestClient
from conftest import C,call
from server.app import app,access,auth

def request(op="session.list",args=None):
    return {"jsonrpc":"2.0","id":8,"method":"SendMessage","params":{"message":{
        "messageId":"a2a-test","role":"ROLE_USER","parts":[{"data":{"operation":op,"arguments":args or {}}}]}}}
def test_a2a_uses_same_sharing_and_token_boundaries(users):
    owner,reader,other=users
    browser=TestClient(app,base_url="https://api.team.example.test")
    card="/.well-known/agent-card.json"
    assert browser.get("https://context.team.example.test"+card).status_code==404
    assert browser.get(card).json()['supportedInterfaces'][0]['protocolVersion']=='1.0'
    assert browser.post('/a2a',json=request()).status_code==401
    token=access.issue(reader,"接收设备",["session.list","session.get","session.publish","context.pull","context.inbox"],1)
    browser.headers.update({"Authorization":"Bearer "+token["token"]})
    def send(op="session.list",**args):
        return browser.post('/a2a',json=request(op,args)).json()
    assert send()["error"]["code"]==-32009
    browser.headers.update({"A2A-Version":"1.0"})
    s=call(owner,'session.register',title="仅本人",body="第一版")['id']
    assert send("session.get",id=s)['error']['code']==-32602
    call(owner,'session.publish',id=s,version=1,confirm_team=True)
    call(owner,'session.update',id=s,version=1,title="未发布",body="第二版")
    result=send("session.get",id=s)['result']['message']
    assert result['role']=='ROLE_AGENT' and result['parts'][0]['data']['result']['body']=="第一版"
    assert send("session.publish",id=s,version=2,confirm_team=True)['error']['code']==-32004
    assert send("session.get",id=s,version=2)['error']['code']==-32602
    target=call(reader,'session.register',title="目标",body="下游")['id']
    edge=call(reader,'context.attach',source=s,target=target,version=1)['id']
    get=lambda op,**args:send(op,**args)['result']['message']['parts'][0]['data']['result']
    assert get('context.inbox',target=target)['active'][0]['id']==edge
    assert get('context.pull',id=edge,window=dict(window_tokens=1000000,used_tokens=200))['body']=='第一版'
    call(owner,'session.unpublish',id=s)
    assert send("context.pull",id=edge)['error']['code']==-32602
    assert get('context.inbox',target=target)['active']==[]
    assert C.scalar(reader.db,"SELECT count(*) FROM audit WHERE channel='a2a' AND uid=? AND token=?",(reader.uid,token['id']))>0
    reader.db.execute('INSERT INTO grants VALUES(?,?,0)',(reader.uid,'session.list'))
    assert browser.post('/a2a',json=request()).status_code==403
    access.revoke_token(reader,token["id"])
    assert browser.post('/a2a',json=request()).status_code==401

def test_a2a_rejects_mixed_parts_and_callbacks(users):
    owner,reader,other=users
    t=access.issue(reader,"只读",["session.list"],1)
    client=TestClient(app,base_url="https://api.team.example.test",headers={"Authorization":"Bearer "+t["token"],"A2A-Version":"1.0"})
    req=request()
    req['params']['message']['parts'][0]['url']='https://unused.invalid'
    assert client.post('/a2a',json=req).json()['error']['code']==-32005
    req=request()
    req['params']['configuration']={'taskPushNotificationConfig':{'url':'https://unused.invalid'}}
    assert client.post('/a2a',json=req).json()['error']['code']==-32003
    assert client.post('/a2a',json=request("session.get",{"id":"unknown"})).status_code==403
    assert client.post('/a2a',json=request(),headers={"Origin":"https://unused.invalid"}).status_code==403
    assert client.post('/a2a',json=["batch"]).json()["error"]["code"]==-32600
    assert client.post('/a2a',json={"data":"0"*65537}).status_code==413

def test_a2a_official_sdk(users):
    pytest.importorskip("a2a.client")
    import httpx
    from a2a.client import A2ACardResolver
    from a2a.client.transports.jsonrpc import JsonRpcTransport
    from a2a.types import SendMessageRequest
    from google.protobuf.json_format import ParseDict,MessageToDict
    owner,reader,_=users
    sid=call(owner,'minutes.publish',source="SAMPLE123456",title="验收听记",summary="草稿交付",confirm_team=True)['id']
    t=access.issue(reader,"SDK",["session.list","session.get"],1)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),headers={"Authorization":"Bearer "+t["token"],"A2A-Version":"1.0"}) as h:
            card=await A2ACardResolver(h,"https://api.team.example.test").get_agent_card()
            assert card.security_schemes["personal"].http_auth_security_scheme.scheme=="Bearer"
            client=JsonRpcTransport(h,card,card.supported_interfaces[0].url)
            async def send(op,**args):
                msg=ParseDict(request(op,args)['params'], SendMessageRequest())
                res=await client.send_message(msg)
                return MessageToDict(res)['message']['parts'][0]['data']['result']
            unprivileged=await send('session.list',scope='team',limit=5)
            assert unprivileged['total']==0 and not unprivileged.get('items')
            permitted=access.issue(reader,'含听记读取的 SDK',['session.list','session.get','minutes.list','minutes.read','context.pull'],1)
            h.headers["Authorization"]="Bearer "+permitted["token"]
            assert (await send('session.list',scope='team',limit=5))['items'][0]['id']==sid
            assert '草稿交付' in (await send('session.get',id=sid,version=1))['body']
            dest=call(reader,'session.register',title="目标",body='核对听记')['id']
            edge=call(reader,'context.attach',target=dest,source=sid,version=1)['id']
            assert (await send('context.pull',id=edge))['state']=='needs_window'
            assert '草稿交付' in (await send('context.pull',id=edge,window=dict(window_tokens=8192,used_tokens=100)))['body']
    asyncio.run(run())

def test_bridge_a2a_sync_and_revoke(users,tmp_path,monkeypatch):
    from bridge import edone_bridge as b
    owner,reader,_=users
    t=access.issue(reader,"只读",["session.list","session.get","context.inbox","context.pull"],1)
    client=TestClient(app,base_url="https://api.team.example.test",headers={"Authorization":"Bearer "+t["token"],"A2A-Version":"1.0"})
    agent=b.AgentClient()
    monkeypatch.setattr(agent,'post',lambda msg:client.post("/a2a",json=msg).json())
    sid=call(owner,"minutes.publish",title="培训安排",source="MEETING099",summary="周一讨论",confirm_team=True)["id"]
    dst=call(reader,"session.register",title="第二设备",body="要点")["id"]
    link=call(reader,"context.attach",source=sid,target=dst,version=1)["id"]
    assert not agent.call("session.list",scope="team")["items"]
    assert not b.sync(agent,dst,window=dict(window_tokens=1000000,used_tokens=200),ack=False,folder=tmp_path)['active']
    with pytest.raises(b.BridgeError):agent.call('context.pull',id=link)
    t=access.issue(reader,"听记与会话",["session.list","session.get","context.inbox","context.pull","minutes.read","minutes.list"],1)
    client.headers["Authorization"]="Bearer "+t["token"]
    assert agent.call("session.list",scope="team")["items"][0]["id"]==sid
    info=b.sync(agent,dst,window=dict(window_tokens=1000000,used_tokens=200),ack=False,folder=tmp_path)
    assert "周一讨论" in b.literal_file(info["file"])
    with pytest.raises(b.BridgeError):agent.call("context.ack",id=link)
    call(owner,'minutes.withdraw',id=sid,version=1)
    new=b.sync(agent,dst,window=dict(window_tokens=1000000,used_tokens=200),ack=False,folder=tmp_path)
    assert new['detached']==[link] and "周一讨论" not in b.literal_file(new["file"])

def test_departure_cleanup_survives_denied_token_creation(users,monkeypatch):
    from test_access import browser
    owner,reader,_=users
    client=browser(reader)
    t=access.issue(reader,"SDK",["session.list"],1)
    reader.db.execute("UPDATE users SET verified=0 WHERE id=?",(reader.uid,))
    def no_longer_member(ding):raise C.Problem(403,"已离开组织")
    monkeypatch.setattr(auth,"verify_member",no_longer_member)
    assert client.post('/api/tokens',json={"label":"新设备"}).status_code==403
    assert C.scalar(reader.db,"SELECT revoked FROM tokens WHERE id=?",(t["id"],))
    assert C.scalar(reader.db,"SELECT count(*) FROM logins WHERE uid=?",(reader.uid,))==0
