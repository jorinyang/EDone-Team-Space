import base64, io, zipfile
import pytest
from conftest import C,call
from server import contributions as live

def prepare(c,name='示例课程题库-v2.md',data=None,**kw):
    body=data or '入库实测\n虚拟小组分组实训\n示例简报'.encode()
    return call(c,'kb.prepare',filename=name,data_base64=base64.b64encode(body).decode(),**kw)

def submit(c,upload,scope='team',**meta):
    return call(c,'kb.submit',upload_id=upload['upload_id'],details=dict(upload['suggested'],**meta),
                scope=scope,confirm=True,confirm_team=scope=='team')

def test_pending_private_team_permissions_and_retract(users):
    admin,author,reader=users
    p=prepare(author)
    assert p['suggested']['version']=='v2' and p['suggested']['exercise']=='实训题'
    assert not call(reader,'kb.list')['items']
    for who in users:
        with pytest.raises(C.Problem):call(who,'kb.read',id=p['upload_id'])
    with pytest.raises(C.Problem):submit(author,p)
    meta=dict(course='示例写作',audience='一线学员',material='练习样稿',answers='含答案',license='允许团队复用')
    with pytest.raises(C.Problem):submit(reader,p,**meta)
    with pytest.raises(C.Problem):call(author,'kb.submit',upload_id=p['upload_id'],details={**p['suggested'],**meta},scope='team',confirm=True)
    first=submit(author,p,'private',**meta)
    assert call(author,'kb.download',id=first['id'])['name']==p['filename']
    for ctx in (admin,reader):
        assert call(ctx,'kb.list')['total']==0
        assert call(ctx,'kb.stats')['documents']==0
        assert not call(ctx,'kb.search',q='虚拟小组')['items']
        for t in ('kb.read','kb.download'):
            with pytest.raises(C.Problem):call(ctx,t,id=first['id'])
    with pytest.raises(C.Problem):call(author,'case.convert',source_id=first['id'])
    with pytest.raises(C.Problem):call(author,'spec.from_knowledge',id=first['id'])
    with pytest.raises(C.Problem):call(reader,'kb.withdraw',id=first['id'],confirm=True)
    team=submit(author,prepare(author),**meta)
    assert team['id']!=first['id']
    assert submit(author,prepare(author),**meta)['id']==team['id']
    hit=call(reader,'kb.search',q='虚拟小组')['items'][0]
    assert hit['id']==team['id'] and 'sha' not in hit and 'device' not in hit
    assert call(reader,'kb.list',collection='exercises',course='写作',audience='一线',material='练习样稿')['total']==1
    assert call(reader,'kb.list',collection='exercises',course='其他')['total']==0
    assert call(reader,'kb.list',collection='mine')['total']==0
    assert call(reader,'kb.check',id=team['id'])['total']==6
    assert '虚拟小组' in call(reader,'kb.read',id=team['id'])['parts'][0]['content']
    assert call(reader,'kb.download',id=team['id'])['sha256']==C.digest('入库实测\n虚拟小组分组实训\n示例简报')
    draft=call(reader,'case.convert',source_id=team['id'])
    assert '虚拟小组' in call(reader,'case.read',id=draft['id'])['body']
    assert call(reader,'spec.from_knowledge',id=team['id'])['preview']
    assert call(reader,'kb.list',collection='duplicates')['total']==0
    assert call(author,'kb.list',collection='duplicates')['total']==1
    assert len(call(author,'kb.read',id=team['id'])['sources'])==2
    assert len(call(reader,'kb.read',id=team['id'])['sources'])==1
    call(author,'kb.withdraw',id=team['id'],confirm=True)
    with pytest.raises(C.Problem):call(reader,'kb.download',id=team['id'])
    with pytest.raises(C.Problem):call(reader,'case.read',id=draft['id'])
    assert call(reader,'kb.search',q='虚拟小组')['items']==[]
    assert call(reader,'kb.list')['total']==0
    live.expire_pending(author.db)
    assert not C.scalar(author.db,"select count(*) from kb_contributions where stage='pending'")

def test_mcp_scopes_and_original_offsets(users):
    _,w,r=users
    c=C.Context(w.db,w.user,'mcp',scopes=['kb.prepare','kb.submit','kb.read','kb.list','kb.search'])
    with pytest.raises(C.Problem):prepare(c)
    p=prepare(c,'流程.md',('a'*16040+'质检步骤').encode(),agent='Codex',device='笔记本')
    record=submit(c,p)
    row=call(r,'kb.read',id=record['id'],limit=5000)
    assert row['agent']=='Codex' and 'device' not in row and row['next']['offset']==5000
    assert call(r,'kb.search',q='质检步骤')['items'][0]['part']==2
    with pytest.raises(C.Problem):call(c,'kb.download',id=record['id'])
    with pytest.raises(C.Problem):call(r,'kb.submit',upload_id=p['upload_id'],details=p['suggested'],scope='private',confirm=True)

def test_text_extraction_and_office_guards(users):
    _,w,_=users
    def pack(inner):
        f=io.BytesIO()
        with zipfile.ZipFile(f,'w') as z:
            z.writestr('[Content_Types].xml','')
            z.writestr('word/document.xml',inner)
        return f.getvalue()
    with pytest.raises(C.Problem):prepare(w,'危险.docx',pack('<!DOCTYPE doc><doc/>'))
    good=pack('<w:document xmlns:w="word"><w:p><w:r><w:t>段落可查</w:t></w:r></w:p></w:document>')
    assert prepare(w,'业务手册.docx',good)['excerpt']=='段落可查'
    with pytest.raises(C.Problem):prepare(w,'错别名.exe',b'hello')
    p=prepare(w,'无正文.png',b'\x89PNG\r\n\x1a\n')
    with pytest.raises(C.Problem):submit(w,p)
    submit(w,p,description='画布示意图')
    assert call(w,'kb.search',q='画布')['items']

@pytest.mark.parametrize('license',['仅供查阅','待核实'])
def test_team_read_permission_is_not_reuse_permission(users,license):
    admin,author,editor=users
    item=submit(author,prepare(author,"清单.csv","任务,负责人,开始\n示例,测试员,2030-10-01".encode()),license=license)
    k=item['id']
    from server import compute_features
    assert call(editor,'kb.read',id=k)['reusable'] is False
    with pytest.raises(C.Problem,match='复用'):
        compute_features.check_source(editor,compute_features.FEATURES['read'],compute_features.Source(id=k))
    assert call(editor,'kb.download',id=k)['name']=='清单.csv'
    project=call(editor,'project.create',title='核验项目',status='active')['id']
    for tool,args in [('case.convert',dict(source_id=k)),('spec.from_knowledge',dict(id=k)),
                      ('project.extract',dict(document=k,project_id=project))]:
        with pytest.raises(C.Problem,match='复用'):call(editor,tool,**args)


def test_http_authorization_and_withdrawal(users):
    from test_access import browser,client
    admin,author,reader=users
    sender,peer=browser(author,"kb"),browser(reader,"kb")
    raw="演示项目中的样例章节".encode()
    payload=dict(filename="示例.md",data_base64=base64.b64encode(raw).decode())
    def post(session,name,**args):
        return session.post('/api/tools/kb.'+name,json=args)
    assert sender.post('/api/tools/kb.prepare',json=payload,headers={"X-Edone-Csrf":""}).status_code==403
    p=post(sender,'prepare',**payload).json()
    upload=p['upload_id']
    path='/files/kb/'+upload
    assert client('kb').get(path).status_code==401
    assert sender.get(path).status_code==404
    args=dict(upload_id=upload,scope='private',confirm=True,details=p['suggested'])
    assert post(peer,'submit',**args).status_code==404
    assert post(sender,'submit',**args).status_code==200
    assert sender.get(path).content==raw
    for other in (peer,browser(admin,"kb")):
        assert other.get(path).status_code==404
        assert post(other,'read',id=upload).status_code==404
        assert post(other,'withdraw',id=upload,confirm=True).status_code==404
    p=post(sender,'prepare',**payload).json()
    args.update(upload_id=p['upload_id'],scope='team')
    assert post(sender,'submit',**args).status_code==422
    assert post(sender,'submit',confirm_team=True,**args).status_code==200
    team_id=p['upload_id']
    path='/files/kb/'+team_id
    response=peer.get(path)
    assert response.status_code==200 and response.content==raw
    assert response.headers['X-SHA256']==C.digest(raw)
    assert 'no-store' in response.headers['Cache-Control']
    reader.db.execute('INSERT INTO grants VALUES(?,?,0)',(reader.uid,'kb.download'))
    assert peer.get(path).status_code==403
    assert post(peer,'read',id=team_id).status_code==200
    reader.db.execute('INSERT INTO grants VALUES(?,?,0)',(reader.uid,'kb.read'))
    assert post(peer,'read',id=team_id).status_code==403
    assert post(peer,'list').json()['total']==0
    assert not post(peer,'search',q='样例').json()['items']
    assert post(peer,'prepare',**payload).status_code==403
    reader.db.execute('DELETE FROM grants WHERE uid=?',(reader.uid,))
    assert post(sender,'withdraw',id=team_id,confirm=True).status_code==200
    assert peer.get(path).status_code==404
    assert post(peer,'list').json()['total']==0
    assert sender.get('/files/kb/'+upload).content==raw

def test_expire_and_check_original(users,monkeypatch):
    _,owner,_=users
    body=b'sample draft'
    p=prepare(owner,'sample.txt',body)
    path=live.original(p['upload_id'],C.digest(body))
    assert prepare(owner,'sample.txt',body)['upload_id']==p['upload_id']
    expires=p['expires']
    monkeypatch.setattr(live,'now',lambda:expires)
    with pytest.raises(C.Problem,match='过期'):submit(owner,p)
    live.expire_pending(owner.db)
    assert not path.exists()
    assert not C.scalar(owner.db,'SELECT count(*) FROM kb_sections')
    p=prepare(owner,'new.txt',body)
    path=live.original(p['upload_id'],C.digest(body))
    path.write_bytes(b'X'*len(body))
    with pytest.raises(C.Problem,match='校验'):submit(owner,p)
    path.write_bytes(body)
    item=submit(owner,p)
    path.write_bytes(b'X'*len(body))
    with pytest.raises(C.Problem,match='校验'):call(owner,'kb.download',id=item['id'])
