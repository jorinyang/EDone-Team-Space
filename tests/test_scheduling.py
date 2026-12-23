import base64,io,zipfile
import pytest
from datetime import datetime
from conftest import C,call
from server import scheduling

@pytest.fixture
def planner(users,monkeypatch):
    monkeypatch.setattr(scheduling,'date_now',lambda:datetime(2026,12,21,12))
    admin,member,ed=users
    id=call(ed,'project.create',title='测试排期',status='active')['id']
    return admin,member,ed,id

def write(c,id,tasks,selected=[1],**kwargs):
    plan=call(c,'project.plan',project_id=id,tasks=tasks)
    return call(c,'project.apply',project_id=id,revision=plan['revision'],tasks=tasks,selected=selected,
                fingerprint=plan['fingerprint'],confirm=True,**kwargs)

def test_real_header_preserves_history_and_separate_dates(planner):
    admin,member,ed,id=planner
    header="序号 | 阶段 | 日期 | 星期 | 时间 | 具体任务/动作 | 责任人（角色·人名） | 交付物/产出"
    src="项目执行细则总表\n"+header+"\n1 | 启动日 | 8/17 | 周一 | 13:30-15:40 | 项目启动会 | 顾问甲 | 一份纪要"
    def get(year=None):
        return call(ed,"project.extract",project_id=id,text=src,year=year)['tasks']
    tasks=get(2026)
    assert tasks[0]['start']=='2026-08-17T13:30' and tasks[0]['end']=='2026-08-17T15:40'
    for v in (tasks,get()):
        plan=call(ed,"project.plan",project_id=id,tasks=v)
        assert not plan['eligible']
        with pytest.raises(C.Problem):write(ed,id,v)
    assert call(ed,'project.get',id=id)['revision']==1
    tasks=get(2027)
    assert tasks[0]['phase']=='启动日'
    with pytest.raises(C.Problem):call(member,'project.plan',project_id=id,tasks=tasks)
    result=write(ed,id,tasks)
    assert result['total']==1
    plan=call(ed,'project.plan',project_id=id,tasks=tasks)
    assert plan['items'][0]['action']=='unchanged' and not plan['eligible']
    assert len(call(ed,'project.get',id=id)['items'])==1

def test_confirm_new_reference_without_rewriting_existing_event(planner):
    _,_,ed,pid=planner
    event=dict(title="第一轮",person="甲",start="2027-02-02",kind="event")
    original=call(ed,"project.item.add",project_id=pid,**event,note="保留备注")
    task=dict(event,ref="task-1")
    renamed=dict(task,title="第一轮复核",start="2027-02-04")
    def preview(row):
        return call(ed,"project.plan",project_id=pid,tasks=[row])["items"][0]
    assert preview(event)["action"]=="unchanged"
    match=preview(task)
    assert match["action"]=="bind" and match["selectable"]
    assert preview(renamed)["action"]=="add"  # Preview alone never stores the reference.
    result=write(ed,pid,[task],acknowledge=True)
    assert result["items"][0]["id"]==original["id"]
    assert call(ed,"project.get",id=pid)["items"]==[original]
    assert call(ed,"project.history",id=pid)["items"][0]["action"]=="bind_ref"
    assert preview(task)["action"]=="unchanged" and not preview(task)["selectable"]
    assert preview(renamed)["action"]=="change"
    write(ed,pid,[renamed],acknowledge=True)
    updated,=call(ed,"project.get",id=pid)["items"]
    assert updated["id"]==original["id"] and updated["title"]==renamed["title"]
    assert updated["note"]==original["note"] and updated["start"]==renamed["start"]

def test_omitted_type_preserves_milestone_in_table_and_ics(planner):
    from server import projects
    _,_,ed,pid=planner
    event=call(ed,"project.item.add",project_id=pid,kind="milestone",title="验收",person="甲",start="2027-03-10")
    def extract(text):
        return call(ed,"project.extract",project_id=pid,text=text)["tasks"][0]
    def preview(row):
        return call(ed,"project.plan",project_id=pid,tasks=[row])["items"][0]
    exported=extract(projects.export_month(ed,"2027-03").decode())
    assert exported["item"]==event["id"]
    assert preview(dict(exported,person="甲"))["action"]=="unchanged"
    row=extract("任务,负责人,开始,类型\n验收,甲,2027-03-11,")
    assert preview(row)["proposed"]["kind"]=="milestone"
    write(ed,pid,[row],acknowledge=True)
    saved,=call(ed,"project.get",id=pid)["items"]
    assert saved["id"]==event["id"] and saved["kind"]=="milestone"
    ordinary=extract("任务,负责人,开始,类型\n验收,甲,2027-03-11,日程")
    assert preview(ordinary)["changes"]==["kind"]
    assert preview(dict(row,title="跟进"))["proposed"]["kind"]=="event"

def test_explicit_add_with_new_reference_for_repeated_title(planner):
    _,_,ed,pid=planner
    task=dict(title="例会",person="甲",phase="周会",operation="add")
    for n,day in enumerate(("01","08","15"),1):
        row=dict(task,start="2027-03-"+day,ref="weekly-"+str(n))
        added=write(ed,pid,[row])["items"][0]
        assert added["action"]=="add"
    def preview(**kwargs):
        return call(ed,"project.plan",project_id=pid,tasks=[dict(row,**kwargs)])["items"][0]
    assert preview()["action"]=="unchanged"
    assert not preview(ref="",start="2027-03-22")["selectable"]
    assert not preview(operation="auto",ref="weekly-4",start="2027-03-22")["selectable"]
    assert not preview(ref="weekly-1",start="2027-03-22")["selectable"]
    assert preview(ref="weekly-4")["action"]!="add"  # Never duplicate an exact match.
    assert len(call(ed,"project.get",id=pid)["items"])==3

def test_pinned_reschedule_cancel_and_partial_rollback(planner):
    admin,_,ed,id=planner
    task=dict(title="初稿",person="顾问甲",phase="评审",start="2027-01-10",ref="plan-1")
    next_=dict(task,title="第一轮核对",start="2027-01-11")
    write(ed,id,[task])
    assert call(ed,'project.plan',project_id=id,tasks=[next_])['items'][0]['action']=='change'
    write(ed,id,[next_])
    task=dict(next_,operation='cancel')
    write(ed,id,[task])
    doc=call(ed,'project.get',id=id)
    assert len(doc['items'])==1 and doc['items'][0]['status']=='cancelled'
    assert not call(ed,'project.calendar',project_id=id)['items']
    assert not call(ed,'project.plan',project_id=id,tasks=[task])['eligible']
    task2=dict(next_,ref='plan-2',title='第二次')
    tasks=[task2,dict(task2)]
    plan=call(ed,'project.plan',project_id=id,tasks=tasks)
    assert plan['eligible']==1
    with pytest.raises(C.Problem):write(ed,id,tasks,[1,2])
    assert call(ed,'project.get',id=id)['revision']==doc['revision']

def test_conflict_ack_and_version_changes(planner):
    a,_,ed,id=planner
    tasks=[dict(title="评审",phase="设计",person="甲",start="2027-03-01T09:10",end="2027-03-01T10:11")]
    def preview():return call(ed,"project.plan",project_id=id,tasks=tasks)
    before=preview()
    pid=call(a,'project.create',title='另一个项目')['id']
    call(a,'project.item.add',project_id=pid,kind="event",title="例会",person="甲、乙",start="2027-03-01")
    def apply(d):return call(ed,'project.apply',project_id=id,revision=d['revision'],tasks=tasks,selected=[1],
                fingerprint=d['fingerprint'],confirm=True,acknowledge=True)
    with pytest.raises(C.Problem,match="冲突"):apply(before)
    assert preview()['items'][0]['conflict_count']==1
    with pytest.raises(C.Problem,match='提示'):write(ed,id,tasks)
    new=preview()
    call(ed,'project.item.add',project_id=id,kind="milestone",title="确认",person="甲",start="2027-03-02")
    with pytest.raises(C.Problem):apply(new)
    apply(preview())
    call(ed,'project.progress',id=id,revision=3,as_of="2026-12-21",status="completed",progress=100)
    tasks[0].update(title="再开一次")
    assert preview()['eligible']==0

def test_parse_multiple_sheets_and_timezone(planner):
    _,member,ed,id=planner
    file=io.BytesIO()
    with zipfile.ZipFile(file,"w") as z:
        z.writestr("[Content_Types].xml","")
        z.writestr("xl/workbook.xml","<workbook/>")
        for n in (1,2):
            z.writestr(f'xl/worksheets/sheet{n}.xml',f"""<worksheet><row><c><v>日期</v></c><c><v>任务</v></c><c><v>负责人</v></c></row>
                <row><c><v>47000</v></c><c><v>下一步{n}</v></c><c><v>顾问</v></c></row></worksheet>""")
    x=call(ed,"project.extract",project_id=id,filename="清单.xlsx",data_base64=base64.b64encode(file.getvalue()).decode(),sheet="表 2")
    assert x['sheets']==['表 1','表 2'] and x['tasks'][0]['title']=='下一步2' and x['tasks'][0]['start'].startswith("2028-")
    src="BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:sample-code\nDTSTART:20270112T160000Z\nDTEND:20270112T173000Z\nSUMMARY:演练\nEND:VEVENT\nEND:VCALENDAR"
    tasks=call(ed,'project.extract',project_id=id,text=src)['tasks']
    assert tasks[0]['start']=='2027-01-13T00:00' and tasks[0]['end']=='2027-01-13T01:30'
    assert not call(ed,'project.plan',project_id=id,tasks=tasks)['eligible']
    for invalid in (src.replace("SUMMARY", "RRULE:FREQ=DAILY\nSUMMARY"),"https://example.org/alice.ics"):
        with pytest.raises(C.Problem):call(ed,'project.extract',project_id=id,text=invalid)
    with pytest.raises(C.Problem):call(member,'project.extract',project_id=id,text=src)
    with pytest.raises(C.Problem):call(ed,"project.extract",project_id=id,filename="demo.csv",data_base64="**bad**")

def test_calendar_round_trip_and_selected_cancel(planner,monkeypatch):
    from server import projects,auth
    _,_,editor,pid=planner
    monkeypatch.setitem(auth.HOSTS,"project","projects.example.org")
    first=call(editor,"project.item.add",project_id=pid,kind="event",title="核对清单",
               start="2027-03-03",person="甲")
    second=call(editor,"project.item.add",project_id=pid,kind="event",title="发布",
                start="2027-03-05",person="乙")
    src=projects.export_month(editor,"2027-03").decode()
    assert "@projects.example.org" in src
    tasks=call(editor,"project.extract",project_id=pid,text=src)["tasks"]
    assert tasks[0]["item"]==first["id"] and tasks[0]["title"]=="核对清单"
    # Exports omit assignees. A person must review and restore them before applying.
    assert not call(editor,"project.plan",project_id=pid,tasks=tasks)["eligible"]
    task=dict(tasks[0],operation="cancel",person="甲")
    write(editor,pid,[task],acknowledge=True)
    assert [r["id"] for r in call(editor,"project.calendar",project_id=pid)["items"]]==[second["id"]]
    assert call(editor,"project.history",id=pid)["items"][0]["changes"]["status"]==["planned","cancelled"]

def test_withdrawn_checklist_invalidates_pending_schedule(planner):
    _,author,editor,pid=planner
    content="任务,阶段,负责人,开始\n核对,准备,顾问,2027-02-03".encode()
    prepared=call(author,"kb.prepare",filename="安排.csv",data_base64=base64.b64encode(content).decode())
    doc=call(author,"kb.submit",upload_id=prepared["upload_id"],scope="team",confirm=True,confirm_team=True,
             details=dict(prepared["suggested"],license="允许团队复用"))["id"]
    parsed=call(editor,"project.extract",project_id=pid,document=doc)
    args=dict(project_id=pid,document=doc,tasks=parsed["tasks"],source_sha=parsed["source_sha"])
    plan=call(editor,"project.plan",**args)
    assert plan["eligible"]==1
    call(author,"kb.withdraw",id=doc,confirm=True)
    with pytest.raises(C.Problem):
        call(editor,"project.apply",**args,revision=plan["revision"],fingerprint=plan["fingerprint"],
             selected=[1],confirm=True)
    assert not call(editor,"project.get",id=pid)["items"]

def test_corrected_schedule_accepts_exact_displayed_local_minutes(planner):
    _,_,ed,pid=planner
    row=dict(title="补充核对",phase="回访",person="甲",ref="visit",
             start="2027-03-01 09:10",end="2027-03-01 10:11")
    canonical={**row,"start":"2027-03-01T09:10","end":"2027-03-01T10:11"}
    def plan(task):return call(ed,'project.plan',project_id=pid,tasks=[task])
    ready=plan(row)
    assert ready['items'][0]['selectable']
    assert ready['fingerprint']==plan(canonical)['fingerprint']
    assert write(ed,pid,[row])['total']==1
    saved,=call(ed,'project.get',id=pid)['items']
    assert (saved['start'],saved['end'])==(canonical['start'],canonical['end'])
    assert plan(row)['items'][0]['action']=='unchanged'
    assert plan(canonical)['items'][0]['action']=='unchanged'

@pytest.mark.parametrize('bad',["2027-02-29 09:10","2027-03-01 24:01","2027-03-01 09:00Z",
                                "2027-03-01 09:10:00","2027-03-01 09:10+08:00","2027-03-01 12:00"])
def test_corrected_times_still_require_real_ordered_local_minutes(planner,bad):
    _,_,ed,pid=planner
    row=dict(title="核对",phase="回访",person="甲",start=bad,end="2027-03-01 10:30")
    item=call(ed,'project.plan',project_id=pid,tasks=[row])['items'][0]
    assert not item['selectable'] and item['errors']
