import pytest
from conftest import C,call
from test_access import browser,client
from server import projects,access

def test_project_timeline_is_atomic_and_records_versions(users):
    admin,reader,editor=users
    pid=call(editor,'project.create',title='课前确认',status="planned")["id"]
    a=call(editor,"project.item.add",kind="staff",title="复核",project_id=pid,person="演练用户",hours=2.5)
    call(editor,'project.progress',id=pid,revision=2,status='active',progress=30,as_of='2026-12-17')
    fields={k:a[k] for k in ("id","kind","person","title","hours","revision","status","start","end","note","url","source")}
    fields.update(hours=3.0,note='只在当前分工中展示')
    call(editor,"project.item.update",**fields)
    with pytest.raises(C.Problem):call(editor,'project.progress',id=pid,revision=3,status='completed',progress=100,as_of='2026-12-18')
    r=call(reader,"project.history",id=pid)
    assert r["total"]==4 and r["revision"]==4 and [x['revision'] for x in r['items']]==[4,3,2,1]
    assert r["items"][0]['changes']['hours']==[2.5,3.0]
    assert r["items"][1]['changes']['progress']==[None,30]
    assert r["items"][0]["changes"]["note"]==[] and fields['note'] not in C.dump(r)
    assert all(x['actor']==editor.user['name'] for x in r["items"])
    projects.initial_versions(reader.db)
    assert call(reader,"project.history",id=pid,offset=2,limit=2)['total']==4
    reader.db.execute('INSERT INTO grants VALUES(?,?,0)',(reader.uid,'project.get'))
    with pytest.raises(C.Problem):call(reader,'project.history',id=pid)

def test_calendar_snapshot_utf8_time_and_access(users):
    admin,reader,editor=users
    pid=call(editor,'project.create',title='课程,班级;排期')["id"]
    def event(title,start,end='',status='recorded'):
        return call(editor,"project.item.add",kind="event",title=title,project_id=pid,start=start,end=end,
                 note="不导出此处备注",person="不导出人员信息",status=status)
    long='演示周末课堂'*15
    ev=event(long,'2026-12-05T09:10','2026-12-05T12:10')
    event("跨月活动","2026-11-30","2026-12-02")
    event("取消活动","2026-12-08",status="cancelled")
    event("下月活动","2027-01-07")
    event("一整天\r\nALARM:demo","2026-12-31")
    with pytest.raises(C.Problem):event("需统一时间精度","2026-12-18","2026-12-19T12:00")
    url="/files/calendar/2026-12"
    assert client('project').get(url).status_code==401
    web=browser(reader,'project')
    f=web.get(url)
    assert f.status_code==200 and f.headers["content-type"].startswith("text/calendar")
    assert all(len(line)<=75 and isinstance(line.decode(),str) for line in f.content.split(b"\r\n"))
    data=f.content.replace(b"\r\n ",b"").decode()
    assert data.count("BEGIN:VEVENT")==3 and "下月活动" not in data and "取消活动" not in data
    assert "DTEND;VALUE=DATE:20261203" in data and "DTEND;VALUE=DATE:20270101" in data
    assert "DTSTART:20261205T011000Z" in data and "DTEND:20261205T041000Z" in data
    assert long in data and "不导出" not in data and "\r\nALARM" not in data
    assert r"课程\,班级\;排期" in data
    assert web.get('/files/calendar/invalid').status_code==422
    only=access.issue(reader,"日历",["project.calendar"],1)
    assert client('api').get(url,headers={'Authorization':"Bearer "+only["token"]}).content==f.content
    reader.db.execute('INSERT INTO grants VALUES(?,?,0)',(reader.uid,'project.calendar'))
    assert web.get(url).status_code==403
