from datetime import date,datetime,timedelta,timezone
from urllib.parse import urlsplit
from . import auth
from .core import *

Status=Literal["planned","active","review","completed","archived"]
Kind=Literal["staff","milestone","resource","event"]
State=Literal["planned","recorded","cancelled"]
Progress=Annotated[int,Field(ge=0,le=100)]
Hours=Annotated[float,Field(gt=0,le=100000)]
Date=Annotated[str,Field(max_length=16)]
EDIT=("editor","admin")
def initial_versions(db):
    for p in rows(db,"""SELECT p.* FROM projects p WHERE NOT EXISTS
                      (SELECT 1 FROM project_changes h WHERE h.project=p.id)"""):
        changes={k:[None,p[k]] for k in ("title","start","end","status","progress","owner","as_of") if p[k] not in (None,"")}
        insert(db,"project_changes",dict(project=p["id"],revision=p["revision"],action="baseline",item="",
                actor='钉钉资料' if p['created_by']=='evidence' else "既有项目",channel="import",happened=p["updated"],changes=dump(changes)))
def record(c,pid,action,before,after):
    fields=("kind","title","start","end","person","hours","status","progress","owner","as_of","description","url","note","source")
    changes={k:[before.get(k),after[k]] if k not in ('description','url','note','source') else []
             for k in fields if k in after and after[k]!=before.get(k) and (before or after[k] not in ("",None))}
    item=after.get("id","") if after.get('project') else ""
    if item and 'title' not in changes:changes['title']=[after['title'],after['title']]
    insert(c.db,"project_changes",dict(project=pid,revision=project(c,pid)["revision"],action=action,item=item,
          actor=c.user['name'],channel=c.channel,happened=now(),changes=dump(changes)))
@tool("project.history","按项目版本倒序核对进度、排期和分工变更。备注、链接与说明只记录是否变化。需同时拥有 project.get。")
def history(c,id:Identifier,limit:Limit=30,offset:Offset=0):
    c.need('project.get')
    p=project(c,id)
    items=rows(c.db,"SELECT * FROM project_changes WHERE project=? ORDER BY revision DESC LIMIT ? OFFSET ?",(id,limit,offset))
    for entry in items:entry["changes"]=parsed(entry["changes"])
    return dict(id=id,revision=p["revision"],items=items,total=scalar(c.db,"SELECT count(*) FROM project_changes WHERE project=?",(id,)))
def dates(start,end,timed=False):
    for val in (start,end):
        if val:
            try:
                if timed and len(val)==16:
                    if datetime.fromisoformat(val).isoformat(timespec="minutes")!=val:raise ValueError()
                elif date.fromisoformat(val).isoformat()!=val:raise ValueError()
            except (ValueError,AssertionError):raise Problem(422,"请使用 YYYY-MM-DD 或 YYYY-MM-DDTHH:mm，北京时间")
    require(not end or start and len(end)==len(start) and end>=start,"请统一起止日期的精度，且结束不能早于开始",422)
def project(c,pid):return found(one(c.db,"SELECT * FROM projects WHERE id=?",(pid,)))
def bundle(c,record):
    record['items']=rows(c.db,'SELECT * FROM project_items WHERE project=? ORDER BY start,updated DESC',(record['id'],))
    return record

def search_terms(q):
    # An English initialism often has no spaces on either side in a Chinese title.
    return re.sub(r"(?<=[\u3400-\u9fff])(?=[A-Za-z])|(?<=[A-Za-z])(?=[\u3400-\u9fff])"," ",q).split()

def project_match(q,titles_only=False):
    field="title" if titles_only else "title||' '||description||' '||owner"
    terms=search_terms(q)
    return " AND ".join([f"instr(lower({field}),lower(?))>0"]*len(terms)) or "1",tuple(terms)

@tool("project.list","查询团队项目、进度、资源、投入与里程碑，可按状态或多个关键词筛选。",loop=True)
def project_list(c,q:Query="",status:Status|None=None,limit:Limit=60,offset:Offset=0):
    clause,terms=project_match(q)
    where=" WHERE (? IS NULL OR status=?) AND "+clause
    a=(status,status,*terms)
    r=rows(c.db,"SELECT * FROM projects"+where+" ORDER BY updated DESC,id LIMIT ? OFFSET ?",(*a,limit,offset))
    return dict(items=[bundle(c,v) for v in r],total=scalar(c.db,"SELECT COUNT(*) FROM projects"+where,a))
@tool("project.get","读取项目与每项安排的当前版本，变更前先读取。",loop=True)
def project_get(c,id:Identifier):return bundle(c,project(c,id))
@tool("project.calendar","查询中国标准时间范围内的公共日程，可指定项目。",loop=True)
def calendar(c,start:Date="",end:Date="",project_id:Identifier|None=None,limit:Limit=100,offset:Offset=0,order:Literal["asc","desc"]="asc"):
    if start:dates(start,end)
    elif end:dates(end,"")
    where=""" FROM project_items i JOIN projects p ON i.project=p.id WHERE i.kind IN ('milestone','event')
    AND i.status!='cancelled' AND i.start!='' AND (? IS NULL OR i.project=?) AND
    substr(COALESCE(NULLIF(i.end,''),i.start),1,10)>=? AND (?='' OR substr(i.start,1,10)<=?)"""
    args=(project_id,project_id,start,end,end)
    direction="DESC" if order=="desc" else "ASC"
    return dict(items=rows(c.db,"SELECT i.*,p.title project_title,p.revision project_revision"+where+" ORDER BY i.start "+direction+",i.id LIMIT ? OFFSET ?",(*args,limit,offset)),
                total=scalar(c.db,'SELECT COUNT(*)'+where,args),timezone="Asia/Shanghai")

@tool("project.create","登记一个已确定的项目。进度未知时留空，日期为 YYYY-MM-DD。",True,EDIT)
def create_project(c,title:Title,description:Note="",status:Status="planned",start:Date="",end:Date="",owner:Label="",progress:Progress|None=None,as_of:Date=""):
    dates(start,end);dates(as_of,"")
    row=dict(id=key("p_"),title=title,description=description,status=status,start=start,end=end,owner=owner,progress=progress,
             as_of=as_of,created_by=c.uid,updated=now(),revision=1)
    insert(c.db,'projects',row)
    record(c,row['id'],'create',{},row)
    return row

@tool("project.update","按 revision 更新项目，填入完整基本信息。不会覆盖项目的日程、投入或资源。",True,EDIT)
def edit_project(c,id:Identifier,revision:Revision,title:Title,description:Note,status:Status,start:Date,end:Date,
                 owner:Label,progress:Progress|None,as_of:Date):
    row=project(c,id);check_version(row,revision)
    dates(start,end);dates(as_of,"")
    update(c.db,'projects',id,dict(title=title,description=description,status=status,start=start,end=end,
                                   owner=owner,progress=progress,as_of=as_of,updated=now(),revision=revision+1))
    record(c,id,'update',row,project(c,id))
    return project(c,id)

@tool("project.progress","只变更项目进度与状态，要求填写记录日期和当前 revision。",True,EDIT,loop=True)
def progress(c,id:Identifier,revision:Revision,status:Status,progress:Progress|None,as_of:Date):
    row=project(c,id);check_version(row,revision)
    require(as_of,"请填写记录日期",422);dates(as_of,"")
    update(c.db,'projects',id,dict(status=status,progress=progress,as_of=as_of,revision=revision+1,updated=now()))
    record(c,id,'progress',row,project(c,id))
    return project(c,id)

def item_values(c,kind,title,person,start,end,hours,url,note,source,status):
    dates(start,end,True)
    require(kind not in ('milestone','event') or start,'日程与里程碑需要日期',422)
    require(kind!='staff' or person,'人员投入需要填写人员',422)
    require(kind!='resource' or url or source or note,'请提供资源链接、资料编号或资源说明',422)
    require(hours is None or kind=='staff','工时只适用于人员投入',422)
    if url:
        u=urlsplit(url)
        require(u.scheme=="https" and u.hostname and not u.username and not u.password and not re.search(r"(?i)[?&](?:token|signature|access_key|key|secret|sig|code)=",url),"请使用不含凭证的 HTTPS 链接",422)
    if source:
        c.need("kb.read")
        if source.startswith('kd_'):
            from .contributions import lookup
            require(lookup(c,source)['scope']=='team','请先选择团队可见资料')
        else:require(has_catalog(c.db) and scalar(c.db,"SELECT 1 FROM kb.docs WHERE id=? AND restricted=0",(source,)),"无效的资料编号",422)
    return dict(kind=kind,title=title,person=person,start=start,end=end,hours=hours,url=url,note=note,source=source,status=status,updated=now())
def touch(c,pid):c.db.execute("UPDATE projects SET updated=?, revision=revision+1 WHERE id=?",(now(),pid))

@tool("project.item.add","向项目添加资源、人员投入、公共日程或里程碑。hours 记录实际人时，不从日程推算。",True,EDIT,loop=True)
def create_item(c,project_id:Identifier,kind:Kind,title:Title,person:Label="",start:Date="",end:Date="",hours:Hours|None=None,
                url:Note="",note:Note="",source:Label="",status:State="planned"):
    project(c,project_id)
    item=item_values(c,kind,title,person,start,end,hours,url,note,source,status)
    row=dict(item,id=key('i_'),project=project_id,revision=1)
    insert(c.db,"project_items",row);touch(c,project_id)
    record(c,project_id,'add_item',{},row)
    return row
@tool("project.item.update","按 revision 修改资源、分工或日程，设 cancelled 保留原记录并从公共日历撤下。",True,EDIT)
def edit_item(c,id:Identifier,revision:Revision,kind:Kind,title:Title,person:Label,start:Date,end:Date,hours:Hours|None,
              url:Note,note:Note,source:Label,status:State):
    current=found(one(c.db,"SELECT * FROM project_items WHERE id=?",(id,)));check_version(current,revision)
    # Cancelling an existing event retains its provenance even if the checklist was withdrawn.
    fields=dict(kind=kind,title=title,person=person,start=start,end=end,hours=hours,url=url,note=note,source=source)
    if (status=="cancelled" and current["status"]=="planned" and kind in ("event","milestone")
            and source.startswith("kd_") and all(current[k]==v for k,v in fields.items())):
        item=dict(status=status,updated=now())
    else:
        item=item_values(c,**fields,status=status)
    update(c.db,"project_items",id,dict(item,revision=revision+1));touch(c,current['project'])
    after=one(c.db,'SELECT * FROM project_items WHERE id=?',(id,))
    record(c,current['project'],'edit_item',current,after)
    return after

def ical_text(value):
    value=re.sub(r"[\x00-\x1f\x7f]+"," ",value)
    return value.replace("\\","\\\\").replace(";","\\;").replace(",","\\,")
def ical_line(line):
    """RFC 5545 folding in octets. Never split a UTF-8 code point."""
    result=bytearray();length=0
    for unit in line:
        b=unit.encode()
        if length+len(b)>75:result.extend(b"\r\n ");length=1
        length+=len(b);result.extend(b)
    return bytes(result)+b"\r\n"
def ical_stamp(d):return d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
def ical_time(s):return ical_stamp(datetime.fromisoformat(s).replace(tzinfo=timezone(timedelta(hours=8))))
def export_month(c,month):
    c.need("project.calendar")
    require(re.fullmatch(r'[1-9]\d{3}-(?:0[1-9]|1[0-2])',month) and month<"9999-12","请选择有效月份",422)
    begin=date.fromisoformat(month+"-01")
    last=(begin+timedelta(days=32)).replace(day=1)-timedelta(days=1)
    items=calendar(c,start=begin.isoformat(),end=last.isoformat(),limit=-1)["items"]
    lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//EDone//Team Schedule 1.0//ZH","CALSCALE:GREGORIAN","X-WR-CALNAME:EDone团队日程 "+month]
    for i in items:
        start=i["start"];end=i["end"]
        lines.extend(["BEGIN:VEVENT","UID:"+i["id"]+"@"+auth.HOSTS["project"],
            "DTSTAMP:"+ical_stamp(datetime.fromtimestamp(i["updated"],tz=timezone.utc)),
            "SEQUENCE:"+str(i["project_revision"]),"CLASS:PRIVATE",
            "SUMMARY:"+ical_text(i["project_title"]+" · "+i["title"]),
            "URL:https://"+auth.HOSTS["project"]+"/?project="+i["project"]])
        if len(start)==10:
            lines.append("DTSTART;VALUE=DATE:"+start.replace("-",""))
            d=date.fromisoformat(end or start)
            if d<date.max:lines.append("DTEND;VALUE=DATE:"+(d+timedelta(days=1)).strftime("%Y%m%d"))
        else:
            lines.append("DTSTART:"+ical_time(start))
            if end and end>start:lines.append("DTEND:"+ical_time(end))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return b"".join(ical_line(l) for l in lines)
