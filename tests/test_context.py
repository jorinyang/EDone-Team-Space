from conftest import *

def test_publish_once_both_views_and_retract(users):
    a,b,z=users
    args=dict(source="https://shanji.dingtalk.com/app/transcribes/123456abcd?test=ignore",
              title="合成验收会议",summary="周三提交",transcript="00:01 讲师：周三提交演练材料")
    with pytest.raises(C.Problem):call(a,"minutes.publish",**args,confirm_team=False)
    assert not call(b,"minutes.list")["items"]
    assert not call(b,"session.list",scope="team")["items"]
    m=call(a,"minutes.publish",**args,confirm_team=True)
    sid=m["id"]
    assert call(a,"minutes.publish",**args,confirm_team=True)["unchanged"]
    assert call(b,"session.list",scope="team")['items'][0]['id']==sid
    assert call(b,"minutes.list")['items'][0]['id']==sid
    assert 'ignore' not in call(b,"minutes.read",id=sid)['body']
    assert call(b,"minutes.read",id=sid,part='transcript')['body']==args['transcript']
    assert call(b,"minutes.read",id=sid,part='summary')['body']==args['summary']
    assert minutes.refresh_index(a.db)==1
    assert len(list((C.KNOWLEDGE/'index'/'听记').glob('*.md')))==1
    target=call(b,'session.register',title='团队交付',body="待办")['id']
    edge=call(b,'context.attach',source=sid,target=target,version=1)['id']
    assert call(b,'context.inbox',target=target)['active'][0]['id']==edge
    payload=call(b,'context.pull',id=edge)
    assert "周三提交" in payload['body']
    call(b,'context.ack',id=edge,sha=payload['sha'])
    with pytest.raises(C.Problem):call(b,'minutes.withdraw',id=sid,version=1)
    with pytest.raises(C.Problem):call(b,"minutes.publish",**args,confirm_team=True)
    call(a,"minutes.withdraw",id=sid,version=1)
    with pytest.raises(C.Problem):call(b,'context.pull',id=edge)
    with pytest.raises(C.Problem):call(b,'minutes.read',id=sid)
    with pytest.raises(C.Problem):call(b,'session.get',id=sid)
    assert call(b,'session.list',scope="team")['total']==0
    assert call(b,'minutes.list')['total']==0
    inbox=call(b,'context.inbox',target=target)
    assert not inbox['active'] and inbox['events'][-1]['kind']=='detach'
    assert minutes.refresh_index(a.db)==1
    assert not list((C.KNOWLEDGE/'index'/'听记').glob('*.md'))

def test_private_versions_and_acknowledgement(users):
    a,b,z=users
    create=lambda c,t:call(c,"session.register",title=t,body="v1",device="工作电脑",agent="Codex")['id']
    src,tgt,third=create(a,'素材'),create(b,'目标'),create(z,'他人目标')
    assert call(b,'session.list',scope='all')['total']==1
    for attacker in [b,z]:
        with pytest.raises(C.Problem):call(attacker,'session.get',id=src)
    call(a,"session.publish",id=src,version=1,confirm_team=True)
    with pytest.raises(C.Problem):call(b,'context.attach',source=src,target=third,version=1)
    edge=call(b,"context.attach",source=src,target=tgt,version=1)['id']
    call(a,'session.update',id=src,version=1,title='私密新版',body='v2-private')
    assert call(b,"context.pull",id=edge)['body']=='v1'
    assert call(b,"session.get",id=src)['title']=='素材'
    assert call(b,"session.list",scope="team",q="私密")['total']==0
    with pytest.raises(C.Problem):call(b,"session.get",id=src,version=2)
    call(a,"session.publish",id=src,version=2,confirm_team=True)
    with pytest.raises(C.Problem):call(b,'context.pull',id=edge)
    assert call(b,"session.get",id=src)['body']=='v2-private'
    edge=call(b,"context.attach",source=src,target=tgt,version=2)['id']
    with pytest.raises(C.Problem):call(z,'context.detach',id=edge)
    call(b,"context.detach",id=edge)
    with pytest.raises(C.Problem):call(b,'context.pull',id=edge)
    call(a,"session.unpublish",id=src)
    with pytest.raises(C.Problem):call(b,'session.get',id=src)
    assert call(a,'session.get',id=src,version=1)['body']=='v1'

def test_source_text_preserves_indentation_line_endings_and_digest(users):
    owner,c,z=users
    text="    第一段\r\n    按原缩进引用  \r\n"
    r=call(c,"session.register",title="  内容  ",body=text)
    got=call(c,"session.get",id=r["id"])
    assert got["body"]==text and got["sha"]==C.digest(text) and got["title"]=="内容"
    mem=call(c,"memory.save",title="记忆",body=text)
    assert call(c,"memory.read",id=mem["id"])["body"]==text
    mid=call(c,"minutes.publish",source="sample456",title="保留原文",transcript=text,confirm_team=True)["id"]
    assert call(z,"minutes.read",id=mid,part="transcript")["body"]==text
    for blank in ("", "   ", "\r\n"):
        with pytest.raises(C.Problem):call(c,"session.register",title="空",body=blank)
        with pytest.raises(C.Problem):call(c,"minutes.publish",title="空",source="blank111",summary=blank,confirm_team=True)

def test_cycle_and_private_memory(users):
    a,b,z=users
    x,y,z=[call(b,'session.register',title=t,body='交接要点')['id'] for t in ['一','二','三']]
    call(b,'context.attach',source=x,target=y,version=1)
    call(b,'context.attach',source=y,target=z,version=1)
    with pytest.raises(C.Problem):call(b,'context.attach',source=z,target=x,version=1)
    m=call(b,'memory.save',title='失败记录',body="缺少输入时停止",session_id=x)
    with pytest.raises(C.Problem):call(a,'memory.read',id=m['id'])
    assert call(b,'memory.read',id=m['id'])['body']=="缺少输入时停止"
    assert len(list(C.STATE.rglob("*.md")))==4
def test_update_invalidates_old_minutes(users):
    a,b,z=users
    args=dict(source="ABCDEFGHI",title="试验",summary="版本一",confirm_team=True)
    r=call(b,"minutes.publish",**args)
    minutes.refresh_index(a.db)
    args['summary']="版本二"
    with pytest.raises(C.Problem):call(b,"minutes.publish",**args)
    rr=call(b,"minutes.publish",version=1,**args)
    assert rr['version']==2
    with pytest.raises(C.Problem):call(a,"session.get",id=r['id'],version=1)
    minutes.refresh_index(a.db)
    assert '版本一' not in ''.join(p.read_text(encoding="utf8") for p in C.KNOWLEDGE.rglob("*.md"))

def test_card_placement_and_disclosure_metadata(users):
    a,b,_=users
    base=call(a,"session.register",title="固定卡片",body="一",device="设备甲")["id"]
    call(a,'canvas.place',id=base,x=173,y=90)
    for i in range(7):call(a,'session.register',title=f"其他端 {i}",body="二",device="设备乙",agent="远端")
    graph=call(a,"canvas.graph")
    assert len({(x["x"],x["y"]) for x in graph['items']})==8
    assert all(x["id"]==base or abs(x["x"]-173)>=304 or abs(x["y"]-90)>=228 for x in graph["items"])
    assert not call(b,"canvas.graph")["items"]
    call(a,"session.publish",id=base,version=1,confirm_team=True)
    call(a,"session.update",id=base,version=1,title="新标题",body="私有草稿")
    v=call(b,'session.get',id=base)
    assert not v["mine"] and v["device"]=="团队" and v["preview"]=="一"

def test_project_edits_and_revoking_permissions(users):
    a,b,z=users
    args={"title":"验收项目"}
    with pytest.raises(C.Problem):call(b,"project.create",**args)
    p=C.dispatch(z,"project.create",args,"test-req-1")
    assert C.dispatch(z,"project.create",args,"test-req-1")==p
    with pytest.raises(C.Problem):C.dispatch(z,"project.create",{"title":"不同请求"},"test-req-1")
    item=call(z,'project.item.add',project_id=p['id'],kind='event',title='确认里程碑',start='2026-12-24T10:00')
    assert call(b,"project.calendar")['total']==1
    with pytest.raises(C.Problem):call(z,'project.progress',id=p['id'],revision=1,status='active',progress=37,as_of='2026-12-17')
    assert call(z,'project.progress',id=p['id'],revision=2,status='active',progress=37,as_of='2026-12-17')['progress']==37
    z.db.execute("INSERT INTO grants VALUES(?,?,0)",(z.uid,'project.create'))
    with pytest.raises(C.Problem):C.dispatch(z,"project.create",args,"test-req-1")

def test_minutes_read_constrains_shared_sessions_and_restored_grants(users):
    from server import access
    admin,reader,author=users
    mid=call(author,"minutes.publish",title="季度复盘",summary="未公开决议",source="access109",confirm_team=True)['id']
    dst=call(reader,"session.register",title="接收目标",body="用户希望复盘")["id"]
    edge=call(reader,"context.attach",source=mid,target=dst,version=1)["id"]
    call(reader,"canvas.place",id=mid,x=0,y=0)
    for channel in ("mcp","a2a"):
        limited=C.Context(reader.db,reader.user,channel,scopes=[t for t in reader.allowed() if t!="minutes.read"])
        assert not call(limited,"session.list",scope="team")["items"]
        graph=call(limited,"canvas.graph")
        assert [i['id'] for i in graph['items']]==[dst] and not graph["links"]
        assert not call(limited,"context.inbox",target=dst)["active"]
        for tool,params in [("session.get",dict(id=mid)),("context.attach",dict(source=mid,target=dst,version=1)),
                            ("context.pull",dict(id=edge)),("minutes.read",dict(id=mid))]:
            with pytest.raises(C.Problem):call(limited,tool,**params)
    assert call(reader,"context.pull",id=edge)["body"].endswith("未公开决议")
    for allowed in [False,True]:
        access.manage(admin,reader.uid,access.SetUser(role="member",active=True,grants={"minutes.read":allowed}))
        inbox=call(reader,"context.inbox",target=dst)
        assert not inbox['active'] and inbox["events"][-1]["kind"]=="detach"
        assert call(reader,"session.list",scope="team")["total"]==int(allowed)
    assert call(reader,"context.attach",source=mid,target=dst,version=1)["id"]!=edge

def test_list_only_grant_omits_body_preview_and_body_matching(users):
    owner,viewer,z=users
    sid=call(owner,'session.register',title="备课安排",body="敏感片段")['id']
    call(owner,"session.publish",id=sid,version=1,confirm_team=True)
    listing=C.Context(viewer.db,viewer.user,"mcp",scopes=["session.list"])
    assert call(listing,"session.list",q="敏感片段")["total"]==0
    assert call(listing,"session.list")["items"][0]["preview"]==""
    assert call(viewer,"session.list",q="敏感片段")["total"]==1

def test_pinned_version_and_atomic_replacement(users):
    owner,reader,z=users
    def session(c,title):
        return call(c,"session.register",title=title,body=title)['id']
    src=session(owner,"第一版名称")
    peer=session(reader,"接收方")
    selfdst=session(owner,"本人目标")
    call(owner,'session.publish',id=src,version=1,confirm_team=True)
    own=call(owner,'context.attach',source=src,target=selfdst,version=1)['id']
    shared=call(reader,'context.attach',source=src,target=peer,version=1)['id']
    call(owner,"session.update",id=src,version=1,title="私有新版",body="未向团队公开")
    pinned=call(owner,"canvas.graph")["links"][0]
    assert (pinned['title'],pinned['version'],pinned['source_version'])==("第一版名称",1,2)
    assert call(owner,'context.inbox',target=selfdst)['active'][0]['source_version']==2
    receipt=call(owner,'context.pull',id=own)
    assert receipt['body']=="第一版名称" and '已有第 2 版' in receipt['prompt']
    for value in [call(reader,'canvas.graph')['links'][0],call(reader,'context.pull',id=shared),
                  call(reader,'context.inbox',target=peer)['active'][0]]:
        assert value["source_version"]==1 and "私有新版" not in str(value)
    with pytest.raises(C.Problem):call(owner,'context.attach',source=src,target=selfdst,version=2,replaces=shared)
    assert call(owner,'context.pull',id=own)['version']==1
    new=call(owner,'context.attach',source=src,target=selfdst,version=2,replaces=own)
    with pytest.raises(C.Problem):call(owner,'context.pull',id=own)
    assert call(owner,'context.pull',id=new['id'])['body']=="未向团队公开"
    call(owner,'context.detach',id=new['id'])
    with pytest.raises(C.Problem):call(owner,'context.attach',source=src,target=selfdst,version=2,replaces=new['id'])
    assert not call(owner,'context.inbox',target=selfdst)['active']
