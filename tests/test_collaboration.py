"""Visible handoff fidelity, client-side admission and fail-closed transitions."""
from conftest import *
from test_bridge import Local
from bridge import edone_bridge as b,edone_history as h,edone_window as w
from types import SimpleNamespace
import json,time,threading

BIG=dict(window_tokens=128000,used_tokens=1000)
SMALL=dict(window_tokens=8192,used_tokens=2048,reserve_tokens=1024)
RAW=" 保留 \r\n  全部文字 👩‍💻\t  \n\n## 2 · 结果与证据 · 3 字\n\n"
CORRECT=" 只改第二版，不要改第一版。 "
def record(extra=''):
    return dict(input_count=3,correction_count=2,output_count=1,milestone_count=1,events=[
        dict(kind='user',text=RAW),dict(kind='decision',text='因需现场验收，改用实操'),
        dict(kind='tool_call',text='internal command'),dict(kind='correction',text=CORRECT),
        dict(kind='correction',text=CORRECT),dict(kind='constraint',text='不可公开原件'),
        dict(kind='attempt',text='曾尝试合并，失去版本依据'),dict(kind='failure',text='未先核对版本'),
        dict(kind='failure',text='未先核对版本'),dict(kind='heartbeat',text='ignore me'),
        dict(kind='milestone',text='已确认第一项'),dict(kind='assistant',text='已交付原文'),
        dict(kind='result',text='起始'+extra+'验收完毕')])
def fixture(users,extra):
    owner=Local(users[0]);reader=Local(users[1])
    source=owner.call('session.register',agent='Codex',device='项目电脑',title='产品版本',process=record(extra))['id']
    owner.call('session.publish',id=source,version=1,confirm_team=True)
    dest=reader.call('session.register',agent='Codex',device='项目电脑',title='新目标',mode='handoff',body='只用于测试')['id']
    link=reader.call('context.attach',source=source,target=dest,version=1)['id']
    return owner,reader,source,dest,link

def test_visible_history_fidelity_counts_permissions_and_versioning(users):
    a=Local(users[0]);z=Local(users[1]);batch=record()
    for mutation in (dict(input_count=2),dict(correction_count=0),dict(input_count=True)):
        with pytest.raises(b.BridgeError):a.call('session.register',agent='Codex',device='项目电脑',title='无效',process={**batch,**mutation})
    bad=record()
    bad['events'][0]['text']='测试密钥'+'ed_'+'0'*43
    with pytest.raises(b.BridgeError):a.call('session.register',agent='Codex',device='项目电脑',title='凭证',process=bad)
    meta=a.call('session.register',agent='Codex',device='项目电脑',title='初稿',process=batch)
    sid=meta['id'];p=meta['process']
    assert p['input_count']==3 and p['correction_count']==2 and p['duplicates']==1 and p['ignored']==2
    assert p['counts']['failure']==1
    with pytest.raises(b.BridgeError):z.call("session.get",id=sid)
    raw=a.call('session.get',id=sid)
    assert raw['sha']==b.sha(raw['body']) and raw['body'].count(CORRECT)==2 and RAW in raw['body']
    assert 'internal command' not in raw['body'] and 'ignore me' not in raw['body']
    events=h.parse(raw['body']);offset=0;records={}
    while offset is not None:
        page=a.call('session.get',id=sid,view='events',offset=offset,limit=5)
        assert 'body' not in page and page['process']['total']==len(events)
        for e in page['events']:
            old=records.get(e['seq'],'')
            assert e['offset']==len(old)
            records[e['seq']]=old+e['text']
        offset=page['next']
    assert list(records.values())==[e['text'] for e in events]
    a.call('session.publish',id=sid,version=1,confirm_team=True)
    v=a.call('session.update',agent='WorkBuddy',device='笔记本',title='修订',id=sid,version=1,process=dict(input_count=1,correction_count=1,output_count=1,milestone_count=0,events=[
        dict(kind='correction',text='保留注释'),dict(kind='assistant',text='已改注释')]))
    assert v['process']['input_count']==4 and v['process']['correction_count']==3
    a.call('session.update',agent='WorkBuddy',device='笔记本',title='补充',id=sid,version=2,mode='handoff',body='补充结果')
    assert z.call('session.get',id=sid)['body']==raw['body']
    assert a.call('session.get',id=sid)['body'].startswith(raw['body'])
    assert a.call('session.get',id=sid,view='events')['events'][-1]['text']=='补充结果'
    with pytest.raises(b.BridgeError):z.call('session.get',id=sid,version=2)

def test_export_filters_and_review(users,tmp_path,monkeypatch):
    monkeypatch.setenv("EDONE_SYNC_DIR",str(tmp_path/'private'))
    messages=[dict(role='user',content=RAW),dict(role='developer',content='excluded'),
              dict(role='assistant',content=[dict(type='thinking',text='excluded'),dict(type='text',text='完成初稿')]),
              dict(role='tool',content='excluded'),dict(role='assistant',phase='commentary',content='进行中的原话'),
              dict(role='assistant',channel='analysis',content='excluded'),
              dict(role='user',content=CORRECT),dict(role='assistant',category='attempt',content='旧版对照'),
              dict(role='assistant',content='处理完成'),dict(role='assistant',content='处理完成')]
    p=b.review_history("\n".join(json.dumps(row) for row in messages),[2])
    assert p['ignored']==3 and p['duplicates']==0 and p['milestone_count']==1 and p['output_count']==4 and p['correction_count']==1 and not p['uploaded']
    read=b.literal_file(p['review_file'])
    assert 'excluded' not in read and json.loads(read)['events'][0]['text']==RAW
    a=Local(users[0])
    args=SimpleNamespace(confirm_private=True,id=None,version=None,agent='研究',device='桌面',alias='review',title='修订',file=p['review_file'])
    got=b.capture(a,args)
    assert got['published'] is None and got['process']['correction_count']==1
    for value in ([dict(role='user',content=[dict(type='image')])],[dict(role='user',content='ed_'+'x'*43)]):
        with pytest.raises(b.BridgeError):b.review_history(json.dumps(value))
    with pytest.raises(b.BridgeError):b.review_history(json.dumps(messages),[3])

def test_projection_preflight_and_local_excerpts(users,tmp_path):
    a,z,sid,dst,eid=fixture(users,'重复分析'*2300)
    pre=z.call('context.inbox',target=dst)['preflight']
    assert pre['sources']==1 and pre['source_bytes']>10000
    r=z.call('context.pull',id=eid)
    assert 'body' not in r and r['state']=='needs_window'
    small=z.call('context.pull',id=eid,limit=1,window=SMALL)
    assert 'body' not in small and small['state']=='needs_local_compaction'
    large=z.call('context.pull',id=eid,window=BIG)
    assert RAW in large['body'] and '重复分析' in large['body']
    for inp in (None,{},dict(used_tokens=1),dict(window_tokens=True,used_tokens=1),dict(window_tokens=100,used_tokens=101),
                dict(window_tokens=20000,used_tokens=19999),dict(**BIG,file='other')):
        with pytest.raises(b.BridgeError):b.sync(z,dst,window=inp,folder=tmp_path)
    assert z.call('context.inbox',target=dst)['active'][0]['ack'] is None
    got=b.sync(z,dst,window=SMALL,folder=tmp_path)
    text=b.literal_file(got['file']);size=got['window']
    assert size['mode']=='local_excerpt' and size['bytes_after']==w.size(text)<=size['available_bytes']<size['bytes_before']
    assert '验收完毕' in text and '不可公开原件' in text and text.count(CORRECT)==2 and b.compact(RAW) in text
    assert '节选' in text and '未先核对版本' in text and '曾尝试合并' in text
    assert '重复分析'*2300 in z.call('session.get',id=sid)['body']
    with pytest.raises(b.BridgeError):b.sync(z,dst,folder=tmp_path)
    assert CORRECT not in b.literal_file(got['file'])
    a.call('session.unpublish',id=sid)
    updated=b.sync(z,dst,window=SMALL,folder=tmp_path)
    assert '已剥离' in b.literal_file(got['file']) and updated['detached']==[eid]

def test_large_user_turn_blocks_and_revocation_during_sync(users,tmp_path,monkeypatch):
    owner,reader,sid,dst,edge=fixture(users,'')
    extra=record();extra['events'][0]['text']='全量用户输入'*1000
    secondary=reader.call('session.register',agent='Codex',device='项目电脑',title='原始输入',process=extra)['id']
    reader.call('context.attach',source=secondary,target=dst,version=1)
    with pytest.raises(b.BridgeError,match='无法安全'):b.sync(reader,dst,window=SMALL,folder=tmp_path)
    assert not any(e['ack'] for e in reader.call('context.inbox',target=dst)['active'])
    original=w.project
    def revoke(*args):
        text=original(*args)
        owner.call('session.unpublish',id=sid)
        return text
    monkeypatch.setattr(w,'project',revoke)
    with pytest.raises(b.BridgeError,match='引用发生变化'):b.sync(reader,dst,window=BIG,folder=tmp_path)
    assert '全量用户输入' not in b.literal_file(tmp_path/dst/'CONTEXT.md')
    assert not any(e['ack'] for e in reader.call('context.inbox',target=dst)['active'])

def test_pinned_host_native_compaction(users,tmp_path,monkeypatch):
    _,z,_,dst,_=fixture(users,'交接'*800)
    monkeypatch.setenv('EDONE_SYNC_DIR',str(tmp_path/'projection'))
    m=tmp_path/'meter.json';request=tmp_path/'meter.json.request.json'
    def meter(target=dst,ago=0,used=60000,nonce=None):
        b.atomic(m,b.compact(dict(target=target,updated=time.time()-ago,used_tokens=used,window_tokens=65536,request_id=nonce)))
    meter(ago=120)
    with pytest.raises(b.BridgeError,match='过期'):b.sync(z,dst,meter=m)
    meter(target='s_'+'f'*20)
    with pytest.raises(b.BridgeError,match='目标会话有误'):b.sync(z,dst,meter=m)
    meter()
    with pytest.raises(b.BridgeError):b.sync(z,dst,meter=m,window=BIG)
    observations=[]
    def host():
        for _ in range(500):
            if request.is_file():
                r=json.loads(b.literal_file(request));observations.append(r)
                meter(used=1000,nonce=r['request_id']);return
            time.sleep(.01)
    t=threading.Thread(target=host);t.start()
    result=b.sync(z,dst,meter=m,request_compaction=True)
    t.join()
    assert not request.exists() and observations[0]['target']==dst and '交接' not in str(observations)
    assert result['window']['host_compacted'] and result['window']['mode']=='full'
    proxy=b.proxy(z,b.request('tools/call',dict(name=b.LOCAL_NAME,arguments={})),dst,meter=m)
    assert '交接'*800 in proxy['result']['content'][0]['text']
    assert b.local_sync_tool(m)['inputSchema']['properties']=={}

def test_meter_changes_during_final_confirmation(users,tmp_path,monkeypatch):
    _,z,_,dst,_=fixture(users,'')
    m=tmp_path/'meter.json'
    def meter(used):
        b.atomic(m,b.compact(dict(target=dst,updated=time.time(),window_tokens=65536,used_tokens=used)))
    meter(100)
    old=z.call
    def call(name,**args):
        result=old(name,**args)
        if name=='context.inbox' and args.get('since',0)>0:meter(65530)
        return result
    monkeypatch.setattr(z,'call',call)
    with pytest.raises(b.BridgeError,match='复检'):b.sync(z,dst,folder=tmp_path,meter=m)
    assert not old('context.inbox',target=dst)['active'][0]['ack']

def test_fork_prefix_is_private_complete_and_independent(users):
    owner,reader,_=users
    a=Local(owner)
    s=a.call('session.register',agent='Codex',device='项目电脑',title='方案',process=record())
    args=dict(id=s['id'],version=1,sha=s['sha'],through=4,title='纠偏后单独验证')
    a.call('session.publish',id=s['id'],version=1,confirm_team=True)
    with pytest.raises(C.Problem):call(reader,'session.fork',**args)
    for amendment in ({'sha':'e'*64},{'through':20}):
        with pytest.raises(C.Problem):call(owner,'session.fork',**{**args,**amendment})
    child=a.call('session.fork',**args)
    assert child['published'] is None and child['process']['correction_count']==2
    entries=a.call('session.get',id=child['id'],view='events')['events']
    assert [e['text'] for e in entries]==[RAW,'因需现场验收，改用实操',CORRECT,CORRECT]
    assert a.call('session.get',id=s['id'])['sha']==s['sha']
    with pytest.raises(C.Problem):call(reader,'session.get',id=child['id'])
    assert not C.scalar(owner.db,'SELECT count(*) FROM links WHERE src=? OR dst=?',(child['id'],child['id']))
