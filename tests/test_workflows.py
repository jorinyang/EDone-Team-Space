from conftest import *
from server import loops,access,app
from datetime import datetime,timezone,timedelta

def spec(c,**options):
    args=dict(name='确认后填写进度',objective='同步阶段进度',rules='检查日期、责任人和完成度',
              allowed=['project.list','project.get','project.progress'],required=['项目','进度'])
    args.update(options)
    return call(c,'spec.save',**args)
def save(c,standard,**options):
    steps=[dict(tool='project.get',args=dict(id='$input.项目')),dict(tool='approve',note='确认进度'),
        dict(tool='project.progress',args=dict(id='$step.1.id',revision='$step.1.revision',status='active',progress='$input.进度',as_of='2026-10-01'))]
    args=dict(name="阶段更新",spec_id=standard['id'],spec_revision=standard['revision'],steps=steps)
    args.update(options)
    return call(c,'workflow.save',**args)
def run_by_id(c,id):return next(r for r in call(c,'workflow.list')['runs'] if r['id']==id)
def test_two_step_gate_and_progress(users):
    admin,member,c=users
    with pytest.raises(C.Problem):spec(member)
    s=spec(c)
    with pytest.raises(C.Problem):save(c,s,steps=[dict(tool='project.progress')])
    with pytest.raises(C.Problem):save(c,s,steps=[dict(tool='project.create')])
    f=save(c,s)
    with pytest.raises(C.Problem):call(admin,'workflow.run',id=f['id'])
    with pytest.raises(C.Problem):call(c,'workflow.run',id=f['id'],inputs={'项目':'p'})
    p=call(c,'project.create',title='演练')
    launch=call(c,'workflow.run',id=f['id'],inputs={'项目':p['id'],'进度':60})
    rid=launch['id']
    for _ in range(3):loops.tick(c.db)
    r=run_by_id(c,rid)
    assert r['status']=='waiting'
    assert 'title' not in r['timeline'][0]['output']
    assert call(c,'project.get',id=p['id'])['progress'] is None
    with pytest.raises(C.Problem):call(C.Context(c.db,c.user,'mcp'),'workflow.review',id=rid,approve=True)
    with pytest.raises(C.Problem):call(admin,'workflow.review',id=rid,approve=True)
    review=loops.review_info(c,rid)
    assert review["plan"]["rules"]=='检查日期、责任人和完成度'
    preview=review['preview']
    assert preview["operation"]["args"]["progress"]==60
    assert preview["operation"]["before"]["title"]=='演练'
    with pytest.raises(C.Problem):loops.review_info(admin,rid)
    with pytest.raises(C.Problem):call(c,'workflow.review',id=rid,approve=True)
    call(c,'workflow.review',id=rid,approve=True,note="已核对",proof=preview['proof'])
    loops.tick(c.db);loops.tick(c.db)
    assert run_by_id(c,rid)['status']=='done'
    after=call(c,'project.get',id=p['id'])
    assert after['progress']==60 and after['revision']==2
    assert C.scalar(c.db,"SELECT count(*) FROM audit WHERE channel='loop' AND action='project.progress' AND result='ok'")==1
    with pytest.raises(C.Problem):call(c,'workflow.review',id=rid,approve=True)
def test_old_standard_and_permissions_stop_run(users):
    admin,_,c=users
    s=spec(c);f=save(c,s)
    p=call(c,'project.create',title='演练')
    start=lambda:call(c,'workflow.run',id=f['id'],inputs={'项目':p['id'],'进度':60})['id']
    rid=start()
    loops.tick(c.db);loops.tick(c.db)
    call(c,'workflow.review',id=rid,approve=True,proof=loops.review_info(c,rid)['preview']['proof'])
    c.db.execute("INSERT INTO grants VALUES(?,?,0)",(c.uid,'project.progress'))
    loops.tick(c.db)
    assert run_by_id(c,rid)['status']=='failed'
    assert call(c,'project.get',id=p['id'])['progress'] is None
    c.db.execute("DELETE FROM grants WHERE uid=? AND tool='project.progress'",(c.uid,))
    rid=start()
    ns=spec(c,id=s['id'],revision=1,rules='要求附加验收意见')
    assert ns['revision']==2
    loops.tick(c.db)
    assert run_by_id(c,rid)['status']=='failed'
    with pytest.raises(C.Problem):start()
def test_event_daily_and_stale_device(users):
    admin,_,c=users
    s=spec(c,required=[])
    automatic=dict(trigger_type='event',trigger_arg='project.create',enabled=True,steps=[dict(tool='project.get',args={'id':'$input.id'})])
    f=save(c,s,**automatic)
    call(admin,'project.create',title='他人的项目')
    loops.tick(c.db)
    assert not call(c,'workflow.list')['runs']
    call(c,'project.create',title='本人的项目')
    loops.tick(c.db);loops.tick(c.db)
    runs=call(c,'workflow.list')['runs']
    assert len(runs)==1 and runs[0]['status']=='done'
    automatic.update(trigger_type='daily',trigger_arg=datetime.now(timezone(timedelta(hours=8))).strftime('%H:%M'),steps=[dict(tool='project.list')])
    save(c,s,**automatic)
    loops.tick(c.db);loops.tick(c.db)
    assert len(call(c,'workflow.list')['runs'])==2
    dev=access.issue(c,'移动设备',None,1)
    remote=C.Context(c.db,c.user,'mcp',dev['id'],dev['scopes'])
    f=save(remote,s,steps=[dict(tool='project.list')])
    rid=call(remote,'workflow.run',id=f['id'])['id']
    access.revoke_token(c,dev['id'])
    loops.tick(c.db)
    assert run_by_id(c,rid)['status']=='failed'
    spec(c,id=s['id'],revision=1,required=[])
    assert not any(v['enabled'] for v in call(c,'workflow.list')['items'])

def test_review_one_decision_per_step_and_stale_inputs(users):
    admin,_,c=users
    s=spec(c,required=[],allowed=['project.item.add'])
    p=call(c,'project.create',title='交付演练')
    steps=[dict(tool="approve",note="核对活动"),
           dict(tool='project.item.add',args=dict(kind='event',title="交付",project_id=p['id'],start="2026-12-22"))]
    f=save(c,s,steps=steps*2)
    start=lambda:call(c,'workflow.run',id=f['id'])['id']
    def approve(r,proof):return call(c,'workflow.review',id=r,approve=True,proof=proof)
    rid=start()
    loops.tick(c.db)
    proposal=loops.review_info(c,rid)['preview']
    assert proposal['operation']['args']['title']=="交付"
    call(c,'project.item.add',kind='event',title='修订',project_id=p['id'],start='2026-12-20')
    with pytest.raises(C.Problem):approve(rid,proposal['proof'])
    proof=loops.review_info(c,rid)['preview']['proof']
    approve(rid,proof)
    loops.tick(c.db);loops.tick(c.db)
    assert run_by_id(c,rid)['status']=='waiting'
    with pytest.raises(C.Problem):approve(rid,proof)
    approve(rid,loops.review_info(c,rid)['preview']['proof'])
    call(c,'project.item.add',kind='event',title='变更',project_id=p['id'],start='2026-12-21')
    loops.tick(c.db)
    assert run_by_id(c,rid)['status']=='failed'
    assert len(call(c,'project.get',id=p['id'])['items'])==3
    rid=start()
    loops.tick(c.db)
    spec(c,id=s["id"],revision=1,rules="新规则")
    before=loops.review_info(c,rid)
    assert 'blocked' in before and before['plan']['rules']=="检查日期、责任人和完成度"
    call(c,'workflow.review',id=rid,approve=False)
    assert run_by_id(c,rid)['status']=='stopped'

def test_review_input_type_is_checked_before_approval(users):
    _,_,c=users
    s=spec(c);f=save(c,s)
    p=call(c,'project.create',title='进度')
    rid=call(c,'workflow.run',id=f['id'],inputs={"项目":p['id'],"进度":"almost"})['id']
    loops.tick(c.db);loops.tick(c.db)
    review=loops.review_info(c,rid)
    assert "progress" in review["blocked"] and "preview" not in review
    with pytest.raises(C.Problem):call(c,'workflow.review',id=rid,approve=True,proof='a'*64)
    assert call(c,'project.get',id=p['id'])['progress'] is None
    call(c,'workflow.review',id=rid,approve=False)

def test_search_ranking():
    from server import retrieval as r
    def row(i,name,**extra):return dict(id=i,name=name,**extra)
    bundled=row('a','星舟客户复盘_案例目录',format='zip')
    raw=row('b','星舟教研社 AI创意挑战赛｜决赛日程表',sha='abc',start_line=17)
    copy=row('c','F01_星舟教研社 AI创意挑战赛｜决赛日程表')
    other=row('d','星舟教研社 AI 创意挑战赛 · 评审规则')
    ranked=r.merge('星舟 AI 创意挑战赛 决赛日期',[('fast',.41,[bundled,copy,raw,other,dict(raw,id='d2')]),('deep',.43,[bundled])],3)
    assert [v['id'] for v in ranked][0]=='b'
    assert 'c' not in [v['id'] for v in ranked]
    assert len({x.get('sha',x['id']) for x in ranked})==3
