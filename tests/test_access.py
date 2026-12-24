"""Only in-process HTTP against isolated SQLite. Never contacts the identity provider."""
from conftest import *
from fastapi.testclient import TestClient
from server.app import app,auth,access,protocol
from urllib.parse import parse_qs,urlsplit
from zipfile import ZipFile
from io import BytesIO
import hashlib,json

def client(host):
    return TestClient(app,base_url='https://'+host+'.team.example.test',follow_redirects=False)
def browser(c,host='mcp'):
    x=client(host)
    url=host+'.team.example.test'
    value=auth.open_login(c.db,c.uid,url,'family-test',C.now()+3600)
    x.cookies.set(auth.COOKIE,value,domain=url,path='/')
    res=x.get('/api/me')
    assert res.status_code==200
    x.headers.update({'Origin':'https://'+url,'X-Edone-Csrf':res.json()['csrf']})
    return x

def test_flow_sso_logout_and_replay(users,monkeypatch):
    with client('work') as b:
        auth_url=auth.AUTH
        result=b.get('/sso/login',params={'next':'/?q=课程%20主题'})
        assert result.status_code==303 and 'Secure' in result.headers['set-cookie']
        assert "Domain=" not in result.headers['set-cookie']
        login=b.get(result.headers['location'])
        target=urlsplit(login.headers['location'])
        assert target.hostname=='login.dingtalk.com'
        query=parse_qs(target.query)
        assert query['redirect_uri']==[auth_url+'/callback']
        assert query['scope']==['openid']
        assert not any(k.lower()=='corpid' for k in query)
        assert query['response_type']==['code'] and query['state'][0]
        assert b.get(result.headers['location']).status_code==401
        monkeypatch.setattr(auth,'exchange_code',lambda code:{'userid':'ding-bootstrap','name':'团队管理员'} if code=='demo' else None)
        back=auth_url+'/callback?state='+query['state'][0]+'&authCode=demo'
        callback=b.get(back)
        assert callback.status_code==303 and b.get(back).status_code==401
        link=callback.headers['location']
        last=b.get(link)
        assert last.status_code==303 and last.headers['location'].startswith("https://work.team.example.test/?q=")
        assert b.get(link).status_code==401
        assert b.get('/api/me').json()['admin']
        assert b.get('https://kb.team.example.test/api/me').status_code==401
        redirect=b.get('https://kb.team.example.test/sso/login?next=/')
        handoff=b.get(redirect.headers['location'])
        assert handoff.headers['location'].startswith('https://kb.team.example.test/sso/finish?ticket=')
        b.get(handoff.headers['location'])
        kb=b.get('https://kb.team.example.test/api/me').json()
        assert kb['id']==b.get('/api/me').json()['id']
        assert b.post('/api/logout').status_code==403
        assert b.post('/api/logout',headers={'Origin':'https://work.team.example.test','x-edone-csrf':kb['csrf']}).status_code==403
        assert b.post('https://kb.team.example.test/api/logout',headers={'Origin':'https://kb.team.example.test','x-edone-csrf':kb['csrf']}).status_code==200
        assert b.get('/api/me').status_code==401
        assert b.get('https://kb.team.example.test/api/me').status_code==401

def test_host_and_nonce_boundaries(users,monkeypatch):
    with client('work') as b,client('auth') as other:
        for t in ("//other.example","/\\example","/%252Fexample","/%0a","/sso/login","https://example.org"):
            assert b.get('/sso/login',params={'next':t}).status_code==400
        assert b.get('/healthz',headers={'Host':'unrelated.invalid'}).status_code==400
        assert b.get('/__course_access').status_code==404
        r=b.get('/sso/login');l=b.get(r.headers['location'])
        state=parse_qs(urlsplit(l.headers['location']).query)['state'][0]
        monkeypatch.setattr(auth,'exchange_code',lambda _:pytest.fail('unexpected upstream call'))
        assert other.get('/callback?state='+state+'&code=other').status_code==403
        assert other.get('/api/members').status_code==401
        assert b.get('/files/bridge/edone').status_code==401
        assert b.get('https://static.team.example.test/api/me').status_code==404
        assert b.get('/api/dingtalk/callback').status_code==403
        r=b.get('https://api.team.example.test/api/dingtalk/callback?authCode=mock&state=abc&url=other')
        assert r.headers['location']==auth.CALLBACK+'?authCode=mock&state=abc'

def rpc(b,method,params=None,i=7):
    body={'jsonrpc':'2.0','method':method,'params':params or {}}
    if i is not None:body['id']=i
    # Native, named tools remain available on the explicit compatibility URL.
    return b.post('/mcp/full',json=body)
def header(secret):return {'Authorization':'Bearer '+secret}
def invoke(b,name,**args):
    res=rpc(b,'tools/call',{'name':name,'arguments':args})
    assert res.status_code==200
    return res.json()['result']

def test_mcp_token_and_personal_permissions(users):
    admin,member,editor=users
    p=browser(member)
    assert p.get('/api/members').status_code==403
    assert p.post('/api/tokens',json={'label':'denied','scopes':['project.create']}).status_code==422
    t=p.post('/api/tokens',json={'label':'local test','scopes':['session.list','session.register']}).json()
    m=client('mcp')
    assert rpc(m,'initialize').status_code==401
    m.headers.update(header(t['token']))
    assert rpc(m,'initialize',{"protocolVersion":"2025-06-18"}).json()['result']['protocolVersion']=='2025-06-18'
    assert rpc(m,'server/discover').json()['result']['serverInfo']['name']=='edone'
    assert rpc(m,'notifications/initialized',i=None).status_code==202
    assert {v['name'] for v in rpc(m,'tools/list').json()['result']['tools']}=={'session.list','session.register'}
    assert invoke(m,'memory.list')['isError']
    assert rpc(m,'tools/call',{'name':'session.register','arguments':{'title':'x','body':'y'}},i=None).status_code==202
    assert invoke(m,'session.list')['structuredContent']['total']==0
    assert not invoke(m,'session.register',mode='handoff',agent='Codex',device='笔记本',title='私有测试',body='交接摘要')['isError']
    assert invoke(m,'session.list')['structuredContent']['total']==1
    assert m.post('/api/tools/session.list',json={}).status_code==401
    assert m.post('https://api.team.example.test/api/tools/session.list',json={}).json()['total']==1
    assert m.post('/mcp',json={},headers={'Origin':'https://other.invalid'}).status_code==403
    a=browser(admin)
    def change(active):
        return a.post('/api/members/'+member.uid,json={'role':'member','active':active,'grants':{'session.register':False}})
    assert change(True).status_code==200
    assert invoke(m,'session.register',mode='handoff',agent='Codex',device='笔记本',title='拒绝',body='资料')['isError']
    assert len(rpc(m,'tools/list').json()['result']['tools'])==1
    assert t['token'] not in p.get('/api/tokens').text
    assert t['token'] not in a.get('/api/audit').text
    assert a.post('/api/tokens/'+t['id']+'/rotate',json={}).status_code==403
    nt=p.post('/api/tokens/'+t['id']+'/rotate',json={}).json()
    assert nt['scopes']==['session.list'] and nt['token']!=t['token']
    assert rpc(m,'tools/list').status_code==401
    m.headers.update(header(nt['token']))
    assert rpc(m,'tools/list').status_code==200
    assert change(False).status_code==200
    assert p.get('/api/me').status_code==401
    assert rpc(m,'tools/list').status_code==401
    assert a.post('/api/members/'+admin.uid,json={'role':'member','active':True,'grants':{}}).status_code==409
    assert change(True).status_code==200
    assert rpc(m,'tools/list').status_code==401

def test_bundle_and_skill_resources(users):
    admin,member,_=users
    b=browser(member)
    zipfile=b.get('/files/bridge/edone')
    assert hashlib.sha256(zipfile.content).hexdigest()==zipfile.headers['X-SHA256']
    with ZipFile(BytesIO(zipfile.content)) as z:
        launchers={app+'-'+action+'.cmd' for app in ('QwenWork','WorkBuddy') for action in ('Check','Connect','Restore')}
        extra={app+'-Personal-'+action+'.cmd' for app in ('QwenWork','WorkBuddy','Codex') for action in ('Check','Connect','Restore')}
        assert set(z.namelist())==launchers|extra|{'edone_personal.py'}|{'edone_memory.py','edone_collab.py','edone_native.py','edone_visible.py','Personal-Handoff.html','README.md','edone_bridge.py','edone_history.py','edone_window.py','edone_login.py','edone_setup.py','SHA256SUMS'}
        for name in extra:
            script=z.read(name).decode('ascii')
            assert 'edone_personal.py' in script and 'Bearer' not in script and 'TOKEN=' not in script
        for name in launchers:
            args=name.removesuffix('.cmd').lower().replace('qwenwork','qwen').replace('workbuddy','buddy').replace('-',' ')
            script=z.read(name).decode('ascii')
            assert script.count('edone_setup.py" '+args+'\r\n')==2
            assert 'login' not in script and 'Bearer' not in script
        for row in z.read('SHA256SUMS').decode().splitlines():
            digest,name=row.split('  ')
            assert hashlib.sha256(z.read(name)).hexdigest()==digest
    content="---\nname: internal-demo\ndescription: 演示安全发布能力\n---\n\n# 检查资料来源"
    def upload(txt,yes=True):
        return b.post('/api/tools/skill.upload',json=dict(filename='SKILL.md',content=txt,confirm_team=yes))
    assert upload(content,False).status_code==422
    assert upload(content+'\n'+'ed_'+'a'*43).status_code==422
    r=upload(content)
    assert r.status_code==200,r.text
    sk=r.json()['id']
    t=b.post('/api/tokens',json={'label':'skills','scopes':['skill.list','skill.read','skill.manifest','skill.download']}).json()
    m=client('mcp');m.headers.update(header(t['token']))
    result=rpc(m,'initialize').json()['result']
    assert protocol.EXT in result['capabilities']['extensions']
    info=rpc(m,'skills/list').json()['result']['skills'][0]
    assert info==rpc(m,'skills/get',{'uri':info['uri']}).json()['result']['skill']
    uri=rpc(m,'resources/list').json()['result']['resources'][0]['uri']
    assert uri==info['uri']
    item=rpc(m,'resources/read',{'uri':uri}).json()['result']['contents'][0]
    assert item['text']==content
    desc=invoke(m,'skill.download',id=sk)['structuredContent']
    raw=m.get(desc['url'])
    assert C.digest(raw.content)==desc['sha256']
    assert rpc(m,'resources/read',{'uri':uri+'x'}).json()['error']
    member.db.execute("INSERT INTO grants VALUES(?,?,0)",(member.uid,'skill.read'))
    assert rpc(m,'resources/read',{'uri':uri}).json()['error']
    assert not b.post('/api/tools/skill.withdraw',json={'id':sk}).is_error
    assert m.get(desc['url']).status_code==404
    assert rpc(m,'skills/list').json()['result']['skills']==[]

def test_workflow_review_is_web_only_even_with_admin_token(users):
    admin=users[0]
    assert admin.can("workflow.review")
    with pytest.raises(C.Problem):access.issue(admin,"复核",["workflow.review"],1)
    issued=access.issue(admin,"工具",None,1)
    assert 'workflow.review' not in issued["scopes"]
    assert "workflow.run" in issued['scopes']
    c=C.Context(admin.db,admin.user,"mcp",scopes=["workflow.review"])
    assert not c.allowed() and not c.can("workflow.review")
