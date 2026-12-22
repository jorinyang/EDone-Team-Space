"""Diff first. Re-read the project, grant set, source and conflicts in one write transaction."""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timedelta
from .core import *
from . import projects as p,handoffs
from .schedule_input import Task,approved,TZ

Tasks=Annotated[list[Task],Field(min_length=1,max_length=200)]
Signature=Annotated[str,Field(pattern="^[a-f0-9]{64}$")]
Pick=Annotated[list[Annotated[int,Field(ge=1,le=200)]],Field(min_length=1,max_length=200)]
def normal(s):return re.sub(r"\s+","",s.casefold())
def key_for(task):return digest(normal(task.ref)) if normal(task.ref) else ""
def date_now():return datetime.now(TZ).replace(second=0,microsecond=0,tzinfo=None)
def span(x):
    a=x['start'];b=x.get('end') or a
    start=datetime.fromisoformat(a)
    finish=datetime.fromisoformat(b)
    if len(b)==10:finish+=timedelta(days=1)
    elif finish==start:finish+=timedelta(minutes=1)
    return start,finish
def phase_of(row):
    if row:
        m=re.match("阶段 · ([^\n]+)",row['note'])
        if m:return m[1]
    return ""
def note_for(item,phase):
    old=item['note'] if item else ""
    if not phase or phase==phase_of(item):return old
    return ("阶段 · "+phase+"\n"+re.sub(r"^阶段 · [^\n]*\n?","",old)).rstrip()
def basic(r):
    if not r:return None
    return dict(id=r['id'],revision=r['revision'],kind=r['kind'],title=r['title'],person=r['person'],
                start=r['start'],end=r['end'],phase=phase_of(r),status=r['status'])
def people(row):
    return {normal(s) for s in re.split(r"[,，、|;；/＋+]",row["person"]) if normal(s)}
def overlaps(a,b):
    try:
        x,y=span(a);u,v=span(b)
        return x<v and y>u and bool(people(a)&people(b))
    except (ValueError,OverflowError):return False

def diff(c,project_id,tasks,document,source_sha):
    c.need("project.get");c.need("project.calendar")
    project=p.project(c,project_id)
    handoffs.confidential(dump([t.model_dump() for t in tasks]))
    if document:
        original=approved(c,document)
        require(original['sha']==source_sha,"来源版本已变化，请重新解析。",409)
    else:require(not source_sha,"请核对来源资料",422)
    current=date_now()
    nodes=rows(c.db,"SELECT * FROM project_items WHERE project=? AND kind IN ('event','milestone') ORDER BY id",(project_id,))
    ids={item['id']:item for item in nodes}
    by_ref={k:v for k,v in c.db.execute("SELECT task_key,item FROM project_task_keys WHERE project=?",(project_id,))}
    scheduled=rows(c.db,"""SELECT i.id,i.revision,i.title,i.person,i.start,i.end,i.project,p.title project_title
          FROM project_items i JOIN projects p ON p.id=i.project WHERE i.status='planned'
             AND i.kind IN ('event','milestone') AND i.start!='' AND p.status NOT IN ('completed','archived')
             AND coalesce(nullif(i.end,''),i.start)>=? ORDER BY i.start,i.id""",(current.date().isoformat(),))
    result=[]
    for n,t in enumerate(tasks,1):
        title=normal(t.title);reference=key_for(t)
        same=[a for a in nodes if normal(a['title'])==title]
        exact=[a for a in same if (a['start'],a['end'],normal(a['person']))==(t.start,t.end,normal(t.person))]
        found_id=t.item or by_ref.get(reference)
        old=ids.get(found_id)
        errors=[];warnings=[]
        if t.warning:errors.append(t.warning)
        if found_id and not old:errors.append("原日程不属于此项目或已不存在")
        if t.item and reference and by_ref.get(reference,t.item)!=t.item:errors.append("任务标识与日程编号不符")
        if not found_id:
            if len(exact)==1:old=exact[0]
            elif exact or not (t.operation=='add' and reference):
                if len(same)==1:old=same[0]
                elif len(same)>1:errors.append("多个同名日程，请选定原日程编号")
        if old and any(r["id"]!=old["id"] for r in exact):errors.append("与另一条已有日程完全相同")
        if not title or len(t.title)>140:errors.append("缺少任务或标题过长")
        if not t.person or len(t.person)>100 or t.person in ('待定','待确认','待核实','-','无','/'):errors.append("请明确负责人")
        if not t.start:errors.append("缺少日期")
        else:
            try:
                p.dates(t.start,t.end,True)
                if span(t.model_dump())[0]<current and (len(t.start)>10 or t.start<current.date().isoformat()):
                    errors.append("历史日期，仅供核对")
                if (project["start"] and t.start[:10]<project["start"]) or (project["end"] and (t.end or t.start)[:10]>project["end"]):
                    warnings.append("超出项目日期")
            except (Problem,ValueError,OverflowError):
                errors.append("请补齐年份并检查起止日期或时段")
        if not t.phase and not phase_of(old):warnings.append("阶段未填")
        if project['status'] in ('completed','archived'):errors.append("项目已结项或归档")
        elif project['status']=='review':warnings.append("项目尚待核实")
        kind=t.kind or (old["kind"] if old else "event")
        proposed=dict(title=t.title,start=t.start,end=t.end,person=t.person,kind=kind,phase=t.phase or phase_of(old),status="planned")
        if t.operation=="cancel":
            proposed["status"]="cancelled"
            if not old:errors.append("未匹配待取消日程")
            elif (t.title,t.start,t.end,t.person)!=(old['title'],old['start'],old['end'],old['person']):
                errors.append("取消前请核对原任务、起止时间和负责人")
            if old:proposed.update(kind=old['kind'],phase=phase_of(old))
        if old and old['status']=='recorded':errors.append("已记录的历史事项，保留原记录")
        if old and old['status']=='cancelled' and t.operation!='cancel':errors.append("原任务已取消，请人工核对")
        if old and old['status']=='planned' and old['start']:
            try:
                if span(old)[1]<=current:errors.append("原任务已过去，需单独核对")
            except (ValueError,OverflowError):errors.append("原记录日期异常")
        if old and not found_id and t.operation=="cancel" and len(same)>1:errors.append("请指定取消哪一条同名日程")
        if old and t.operation=='auto' and not found_id and not exact:
            warnings.append("同名匹配，请核对原日程")
        if not old and t.operation=="change":errors.append("改期未匹配原日程")
        before=basic(old)
        changes=[k for k in proposed if not old or proposed[k]!=before[k]]
        if old and not changes:
            action="bind" if t.operation!="cancel" and reference and reference not in by_ref else "unchanged"
        elif t.operation=="cancel":action="cancel"
        elif old:action="change"
        else:action="add"
        if t.operation=="add" and old and changes:errors.append("同名任务已存在，请核对变更或填写独立任务标识")
        if old and len(note_for(old,t.phase))>4000:errors.append("原有备注较长，请单独编辑")
        if action!="unchanged" and not c.can("project.item.add" if action=="add" else "project.item.update"):
            errors.append("无相应写入权限")
        if old and old['source'] and not c.can("kb.read"):errors.append("缺少原任务资料读取权限")
        if old and document and old['source'] and old['source']!=document:
            warnings.append("保留原任务关联的资料")
        result.append(dict(line=n,position=t.position or f"第 {n} 项",action=action,old=before,proposed=proposed,
                 changes=changes,errors=errors,warnings=warnings,conflicts=[],ref=reference))
    # Block ambiguous changes as a group rather than quietly taking the last row.
    groups=defaultdict(list)
    for v in result:
        x=v['proposed']
        if v['old']:groups['id:'+v['old']['id']].append(v)
        if v['ref']:groups["ref:"+v['ref']].append(v)
        if not v['ref'] and not v["old"]:groups["title:"+normal(x['title'])].append(v)
        groups["same:"+dump([normal(x['title']),x['start'],x['end'],normal(x['person'])])].append(v)
    for group in groups.values():
        if len(group)<2:continue
        if all(v["proposed"]==group[0]['proposed'] and v['old']==group[0]['old'] for v in group):
            for v in group[1:]:v["errors"].append("与第 "+str(group[0]['line'])+" 项重复")
        else:
            for v in group:v["errors"].append("多条安排指向同一任务，请核对标识和时间")
    for v in result:
        if v['action'] in ('cancel','unchanged','bind') or v['errors']:continue
        old=v['old']
        for other in scheduled:
            if old and other['id']==old['id']:continue
            if overlaps(v['proposed'],other):
                v['conflicts'].append(dict(id=other["id"],revision=other['revision'],title=other['title'],
                     project=other['project_title'],start=other['start'],end=other['end']))
        for other in result:
            if other is v or other['errors'] or other['action'] in ('cancel','unchanged','bind'):continue
            if overlaps(v["proposed"],other["proposed"]):
                v['conflicts'].append(dict(line=other["line"],title=other['proposed']['title'],start=other['proposed']['start'],end=other['proposed']['end']))
    for v in result:
        v['errors']=list(dict.fromkeys(v['errors']))
        v['selectable']=not v['errors'] and v['action']!='unchanged'
        v['conflict_count']=len(v['conflicts'])
        v["conflict_sha"]=digest(dump(v["conflicts"]))
        v["conflicts"]=v["conflicts"][:5]
    signature=digest(dump([c.uid,project_id,project['revision'],document,source_sha,current.date().isoformat(),result]))
    return dict(project_id=project_id,revision=project['revision'],fingerprint=signature,
         items=result,total=len(result),eligible=sum(v['selectable'] for v in result),timezone='Asia/Shanghai')

@tool("project.plan","预演执行清单中的新增、改期、取消和冲突。仅比对，不写日程。先检查任务、负责人、日期和阶段，再由人勾选。",False,p.EDIT)
def preview(c,project_id:Identifier,tasks:Tasks,document:Identifier|None=None,source_sha:Signature|None=None):
    return diff(c,project_id,tasks,document,source_sha)

@tool("project.apply","人工逐项确认后按预演指纹写入选中行。校验项目版本、权限和冲突，旧计划整批拒绝。",True,p.EDIT)
def apply(c,project_id:Identifier,tasks:Tasks,revision:Revision,fingerprint:Signature,selected:Pick,confirm:bool,
          document:Identifier|None=None,source_sha:Signature|None=None,acknowledge:bool=False):
    c.need("project.plan")
    require(confirm,"请先核对每项变更，确认纳入团队排期。",422)
    plan=diff(c,project_id,tasks,document,source_sha)
    check_version(plan,revision)
    require(plan["fingerprint"]==fingerprint,"计划、时间或冲突已有变化，请重新预演",409)
    require(len(set(selected))==len(selected) and max(selected)<=plan["total"],"请重新核对选择项",422)
    out=[]
    for index in selected:
        item=plan["items"][index-1]
        require(item['selectable'],"选中项包含未解决的问题或无变化记录。",422)
        require(acknowledge or not (item['warnings'] or item['conflicts']),"请先复核所选行的提示和冲突",422)
        task=item["proposed"]
        old=item['old']
        if old:
            c.need("project.item.update")
            row=found(one(c.db,"SELECT * FROM project_items WHERE id=? AND project=?",(old["id"],project_id)))
            check_version(row,old['revision'])
        else:
            c.need("project.item.add");row=None
        values={k:task[k] for k in ("kind","title","person","start","end","status")}
        values.update(note=note_for(row,task['phase']),hours=None,url=row['url'] if row else "",
                      source=(row and row['source']) or document or "")
        if item['action']=="bind":
            # The key belongs to the project. Leave all event data and its revision intact.
            r=row
            p.touch(c,project_id)
            p.record(c,project_id,"bind_ref",row,row)
        elif row:r=p.edit_item(c,row['id'],row['revision'],**values)
        else:r=p.create_item(c,project_id,**values)
        if item['ref']:
            c.db.execute("INSERT OR IGNORE INTO project_task_keys VALUES (?,?,?)",(project_id,item['ref'],r['id']))
            require(scalar(c.db,"SELECT item FROM project_task_keys WHERE project=? AND task_key=?",(project_id,item["ref"]))==r['id'],"任务标识已占用",409)
        out.append(dict(line=index,id=r["id"],action=item['action'],revision=r['revision']))
    return dict(id=project_id,revision=p.project(c,project_id)['revision'],items=out,total=len(out))
