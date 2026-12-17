from conftest import *
from bridge import edone_bridge as b
from server import protocol,access,app
import json

class Local(b.Client):
    def __init__(self,c):
        super().__init__()
        t=access.issue(c,'test',None,1)
        self.c=C.Context(c.db,c.user,'mcp',t['id'],t['scopes'])
    def post(self,msg):return protocol.handle(self.c,msg)
def dws(args):
    task=args[2]
    if args[0]=='+detail':
        return dict(complete=True,taskUuid=task,basic=dict(success=True,result=dict(title='示范会议',taskUuid=task,startTime=1796733092000)),
            summary=dict(success=True,result=dict(generatingStatus='COMPLETED',fullSummary='已确定 <time data-ts="0">周三</time> 上课 ![图片](https://example.org/p?Signature=redactme123)')))
    paragraphs=[dict(startTime=40000*i,nickName='老师',unionId='private-field',paragraph='讨论课堂安排。') for i in range(10)]
    return dict(ok=True,meta=dict(pagination=dict(endpoint_exhausted=True)),data=dict(paragraphCount=10,paragraphList=paragraphs,complete=True,taskUuid=task))

def test_two_people_preview_publish_recall(users,tmp_path,monkeypatch):
    _,a,z=users
    monkeypatch.setenv('EDONE_SYNC_DIR',str(tmp_path/'private'))
    sender=Local(a);receiver=Local(z)
    draft=b.prepare('https://shanji.dingtalk.com/app/transcribes/meeting001?not=needed',read=dws)
    assert 'redactme123' not in str(draft) and '<time' not in draft['summary'] and 'private-field' not in str(draft)
    assert draft['transcript'].count('老师')==10 and draft['occurred']=='2026-12-08'
    p=b.review_draft(draft)
    assert not p['published'] and receiver.call('minutes.list')['total']==0
    with pytest.raises(b.BridgeError):b.publish(sender,draft,False)
    result=b.publish(sender,json.loads(b.literal_file(p['review_file'])),True,agent='千问办公',device='项目电脑')
    assert result['verified'] and result['transcript_sha256']==b.sha(draft['transcript'])
    assert result['handoff_sha256']==receiver.call('session.get',id=result["id"])['sha']
    assert result['handoff_sha256']==receiver.call('minutes.read',id=result["id"])['sha256']
    assert result['id'] in result['context_url'] and result['id'] in result['kb_url']
    assert receiver.call('minutes.list')['total']==1
    assert receiver.call('session.list',scope='team')['items'][0]['id']==result['id']
    target=receiver.call('session.register',mode='handoff',agent='Codex',device='设备甲',title="课程改版",alias='outline',body="教学目标")['id']
    mem=receiver.call('memory.save',agent='WorkBuddy',device='电脑',title='个人检查',body='教室需要投影仪。')['id']
    link=receiver.call('context.attach',source=result['id'],target=target,version=1)['id']
    r=b.sync(receiver,target,[mem],window=dict(window_tokens=1000000,used_tokens=200))
    assert r['references'][0]['id']==link
    path=Path(r['file'])
    text=path.read_text(encoding='utf-8')
    assert b.sha(text)==r['sha256'] and '教室需要投影仪' in text and '周三' in text
    assert receiver.call('context.inbox',target=target)['active'][0]['ack']
    assert b.proxy(receiver,b.request('tools/list'),target)['result']['tools'][-1]['name']==b.LOCAL_NAME
    assert '讨论课堂' in b.proxy(receiver,b.request('tools/call',{'name':b.LOCAL_NAME,'arguments':dict(window_tokens=1000000,used_tokens=200)}),target)['result']['content'][0]['text']
    sender.call('minutes.withdraw',id=result['id'],version=1)
    r=b.sync(receiver,target,window=dict(window_tokens=1000000,used_tokens=200))
    assert not r['active'] and r['detached']==[link]
    assert '周三' not in path.read_text(encoding='utf-8') and '已剥离' in path.read_text(encoding='utf-8')
    assert receiver.call('minutes.list')['total']==0
    with pytest.raises(b.BridgeError):receiver.call('context.pull',id=link)
    assert not b.sync(receiver,target,window=dict(window_tokens=1000000,used_tokens=200))['detached']
    with pytest.raises(b.BridgeError):b.proxy(receiver,b.request('tools/call',dict(name=b.LOCAL_NAME,arguments={'file':'invalid'})),target)
def test_partial_is_blocked():
    def short(args):
        doc=dws(args)
        if 'meta' in doc:doc['meta']['pagination']['endpoint_exhausted']=False
        return doc
    with pytest.raises(b.BridgeError):b.prepare('meeting001',read=short)
    assert not b.prepare('meeting001','summary',short)['transcript']
    for invalid in ('https://example.org/other','abc','a & b','abcde"abc'):
        with pytest.raises(b.BridgeError):b.prepare(invalid,read=dws)
def test_paginated_working_files_and_fail_closed(users,tmp_path):
    a,bob,_=users
    sender=Local(a);receiver=Local(bob)
    source=sender.call('session.register',mode='handoff',agent='Codex',device='项目机',title='长文',body='正文'*76000)['id']
    sender.call('session.publish',id=source,version=1,confirm_team=True)
    target=receiver.call('session.register',mode='handoff',agent='Codex',device='项目机',title='接收',body='目标')['id']
    link=receiver.call('context.attach',source=source,target=target,version=1)['id']
    result=b.sync(receiver,target,window=dict(window_tokens=1000000,used_tokens=200),ack=False,folder=tmp_path)
    assert result['active']==[link] and Path(result['file']).read_text(encoding='utf-8').count('正文')==76000
    assert not receiver.call('context.inbox',target=target)['active'][0]['ack']
    receiver.c.scopes.remove('session.get')
    with pytest.raises(b.BridgeError):b.sync(receiver,target,window=dict(window_tokens=1000000,used_tokens=200),folder=tmp_path)
    assert '正文' not in Path(result['file']).read_text(encoding='utf-8')
    with pytest.raises(b.BridgeError):b.sync(receiver,'../other',folder=tmp_path)

def test_stdio_meeting_review_is_pinned_and_opt_in(users,tmp_path,monkeypatch):
    _,author,teammate=users
    monkeypatch.setenv("EDONE_SYNC_DIR",str(tmp_path/'review-dir'))
    client=Local(author)
    local=b.LocalMinutes(read=dws)
    def call(tool,**args):
        msg=b.request("tools/call",dict(name='edone.minutes.'+tool,arguments=args))
        return b.proxy(client,msg,meetings=local)['result']['structuredContent']
    decl=lambda m:[s['name'] for s in b.proxy(client,b.request('tools/list'),meetings=m)['result']['tools']]
    assert "edone.minutes.prepare" not in decl(None)
    assert set(decl(local))==set(decl(None))|{r['name'] for r in b.REVIEW_TOOLS}
    m=b.request("tools/call",dict(name="edone.minutes.prepare",arguments=dict(source="meeting001",parts="both")))
    with pytest.raises(b.BridgeError):b.proxy(client,m)
    del m['id']
    assert b.proxy(client,m,meetings=local) is None and not local.pending
    with pytest.raises(b.BridgeError):call('prepare',source='example.com',parts='summary')
    draft=call("prepare",source="meeting001",parts="both")
    assert draft['published'] is False and "讨论课堂" not in str(draft)
    did=draft['draft_id']
    assert not client.call("minutes.list")["items"]
    with pytest.raises(b.BridgeError):call("inspect",draft_id=did,path=str(tmp_path))
    with pytest.raises(b.BridgeError):call("publish",agent="Codex",device="展示机",draft_id=did,sha256=draft['sha256'],confirm_team=False)
    with pytest.raises(b.BridgeError):call("publish",agent="Codex",device="展示机",draft_id=did,sha256=draft['sha256'],confirm_team=1)
    file=Path(draft['review_file'])
    saved=json.loads(file.read_text(encoding='utf8'))
    saved.update(summary='修订后内容',transcript='')
    file.write_text(json.dumps(dict(saved,source="meeting002")),encoding="utf8")
    with pytest.raises(b.BridgeError):call('inspect',draft_id=did)
    file.write_text(json.dumps(saved,ensure_ascii=False),encoding='utf8')
    with pytest.raises(b.BridgeError):call("publish",agent="Codex",device="展示机",draft_id=did,sha256=draft['sha256'],confirm_team=True)
    fresh=call("inspect",draft_id=did)
    assert fresh['transcript_chars']==0 and "修订后内容" not in str(fresh)
    client.c.scopes.remove("minutes.publish")
    assert "edone.minutes.publish" not in decl(local)
    with pytest.raises(b.BridgeError):call("publish",agent="Codex",device="展示机",draft_id=did,sha256=fresh['sha256'],confirm_team=True)
    client.c.scopes.append("minutes.publish")
    r=call("publish",agent="Codex",device="展示机",draft_id=did,sha256=fresh['sha256'],confirm_team=True)
    assert r["verified"] and r['transcript_size']==0
    other=Local(teammate)
    assert other.call("minutes.read",id=r["id"],part="summary")['body']=="修订后内容"
    assert other.call("session.get",id=r['id'])['sha']==r['handoff_sha256']
    with pytest.raises(b.BridgeError):call("publish",agent="Codex",device="展示机",draft_id=did,sha256=fresh['sha256'],confirm_team=True)
