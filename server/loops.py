"""Version-pinned, bounded workflows. Data-in, typed tools, explicit human gates, no eval."""
from __future__ import annotations
from datetime import datetime,timezone,timedelta
from .core import *
from .handoffs import confidential
from . import projects

EDIT=('editor','admin')
ToolName=Annotated[str,Field(pattern=r'^[a-zA-Z0-9_.-]{1,80}$')]
FieldName=Annotated[str,Field(pattern=r'^[A-Za-z0-9_\u4e00-\u9fff]{1,60}$')]
class Step(Model):
    tool:ToolName
    args:dict[str,Any]={}
    note:Annotated[str,Field(max_length=500)]=""
def decoded(r,*keys):
    return {k:(parsed(v) if k in keys else v) for k,v in r.items()}
def get_spec(c,id):
    return decoded(found(one(c.db,"SELECT * FROM specs WHERE id=?",(id,))),"required","allowed")
def flow(c,id):
    row=found(one(c.db,"SELECT * FROM workflows WHERE id=? AND owner=?",(id,c.uid)))
    return decoded(row,"steps")
def bind(c,object):
    c.db.execute("INSERT OR REPLACE INTO bindings VALUES(?,?,?,?)",(object,c.token,dump(c.allowed()),now()))
def check_binding(c,identifier):
    b=found(one(c.db,'SELECT * FROM bindings WHERE object=?',(identifier,)))
    tools=set(parsed(b['scopes']))
    if b['token']:
        tok=one(c.db,'SELECT * FROM tokens WHERE id=? AND uid=? AND revoked IS NULL AND expires>?',(b['token'],c.uid,now()))
        require(tok,'原始设备令牌已失效，请重新保存流程')
        tools &= set(parsed(tok['scopes']))
    return tools
class Source(Model):
    doc:Identifier
    part:Annotated[int,Field(ge=1,le=500000)]
    offset:Annotated[int,Field(ge=0,le=5000000)]
    fingerprint:Annotated[str,Field(pattern="^[a-f0-9]{64}$")]

def evidence(c,doc,part,offset):
    from .knowledge import doc_info
    c.need("kb.read")
    require(not doc.startswith("m_"),"请先把听记整理为可引用的知识资料",422)
    row=doc_info(c,doc)
    require(not row["restricted"] and row["format"]!="hlink","仅能引用团队可读的非受限正文")
    require(row.get("reusable",True),"未获团队复用许可，暂不能转为标准")
    from .contributions import passage_source
    table,column,value=passage_source(row)
    p=found(one(c.db,f"SELECT label,substr(content,?,16000) text FROM {table} WHERE {column}=? AND part=?",
               (offset+1,value,part)),"未找到该段正文")
    require(p["text"].strip(),"所选段落没有可提取的文字",422)
    label=flat(p["label"] or f"第 {part} 段",140)
    fingerprint=digest(dump([doc,part,offset,row["sha"],p["text"],label]))
    return row,p["text"],dict(doc=doc,part=part,offset=offset,fingerprint=fingerprint),label

@tool("spec.from_knowledge","从知识库原文当前段落提取可编辑的执行与验收标准草稿，保留出处。仅预览，确认后用 spec.save 保存。")
def draft_standard(c,id:Identifier,part:Annotated[int,Field(ge=1,le=500000)]=1,offset:Annotated[int,Field(ge=0,le=5000000)]=0):
    c.need("spec.list")
    row,body,source,label=evidence(c,id,part,offset)
    title=flat(row["name"],98)
    candidates=[]
    for l in re.split(r"[\n\r]+|(?<=[。！？])",body):
        text=re.sub(r"\s+"," ",l).strip(" *#·-|>\t")
        if len(text)<5 or re.match(r"(?:https?://|!\[|data:)",text,re.I) or text in candidates:continue
        candidates.append(text)
    preferred=[s for s in candidates if re.search(r"核对|检查|标准|必须|负责|确认|要求|应当|不得|流程|复核|记录|评审|条件|达标|验收|输出|禁止|不能|确保|校验|提交|期限|清单|差异",s)]
    lines=preferred[:8] or candidates[:6] or [flat(body,240)]
    quotes="\n".join("· "+l[:240]+("…" if len(l)>240 else "") for l in lines)
    rules=(f"适用范围\n依照《{title}》的「{label}」核对本次交付，注明适用对象与版本。\n\n"
           f"核对要点（原文摘录）\n{quotes}\n\n"
           "验收\n逐项附上结果与证据。遇到缺失、冲突或不适用项，说明原因并交负责人确认。未确认前保留待核状态。")
    confidential(title+"\n"+rules+"\n"+label)
    tools=[n for n in ("kb.check","kb.read","kb.search") if c.can(n) and TOOLS[n].loop and (n!="kb.check" or c.can("kb.read"))]
    return dict(draft=dict(name=title+" · 执行与验收标准",objective="依据《"+title+"》核对交付内容，记录偏差与验收依据",
                           rules=rules,required=["核对对象"],allowed=tools,source=source),
                label=label,title=title,excerpts=len(lines),preview=True)

@tool("spec.list","读取团队协作标准、必填字段及允许的步骤。")
def standards(c):
    items=[decoded(r,"required","allowed") for r in rows(c.db,"SELECT * FROM specs ORDER BY updated DESC,rowid DESC")]
    if c.can("kb.read"):
        refs={r['spec']:r for r in rows(c.db,"""SELECT o.* FROM spec_sources o JOIN kb_contributions k ON k.id=o.doc
               JOIN users u ON u.id=k.owner AND u.active=1 WHERE k.stage='team'""")}
        if has_catalog(c.db):refs.update({r['spec']:r for r in rows(c.db,"SELECT o.* FROM spec_sources o JOIN kb.docs d ON d.id=o.doc WHERE d.restricted=0")})
        for r in items:
            if r['id'] in refs:r["origin"]=refs[r["id"]]
    return dict(items=items,tools=[n for n in c.allowed() if TOOLS[n].loop])
@tool("spec.save","新建或更新目标、执行规则、必填输入和允许工具。规范更新会停用旧流程，需复核版本。",True,EDIT)
def save_spec(c,name:Title,objective:Title,rules:Note,allowed:Annotated[list[ToolName],Field(min_length=1,max_length=30)],
              required:Annotated[list[FieldName],Field(max_length=16)]=[],id:Identifier|None=None,revision:Revision|None=None,
              source:Source|None=None):
    if source:
        require(not id,"标准出处在首次保存时确定",422)
        c.need("spec.from_knowledge");c.need("spec.list")
        _,_,proof,label=evidence(c,source.doc,source.part,source.offset)
        require(proof["fingerprint"]==source.fingerprint,"原文已更新，请重新转换并核对",409)
    require(rules and all(t in TOOLS and TOOLS[t].loop and c.can(t) for t in allowed),'请填写规则并选择允许编排的工具',422)
    confidential(name+'\n'+objective+'\n'+rules)
    record=dict(name=name,objective=objective,rules=rules,required=dump(required),allowed=dump(sorted(set(allowed))),updated=now())
    if id:
        old=get_spec(c,id)
        require(old['owner']==c.uid or c.admin)
        check_version(old,revision)
        update(c.db,'specs',id,dict(record,revision=revision+1))
        c.db.execute("UPDATE workflows SET enabled=0 WHERE spec=?",(id,))
    else:
        id=key("sp_")
        insert(c.db,'specs',dict(record,id=id,revision=1,owner=c.uid,active=1))
    if source:insert(c.db,"spec_sources",dict(spec=id,label=label,**proof))
    return dict(id=id,revision=get_spec(c,id)['revision'])
def validate_steps(c,spec,steps):
    for i,step in enumerate(steps):
        if step["tool"]=="approve":
            require(step.get("note"),"请填写人工复核要求",422)
            continue
        tool=step["tool"]
        require(tool in spec['allowed'] and tool in TOOLS and TOOLS[tool].loop,"标准未允许这项能力")
        c.need(tool)
        if TOOLS[tool].write:require(i and steps[i-1]['tool']=='approve','写入步骤前需要人工确认节点',422)
        require(isinstance(step['args'],dict),"请检查工具参数",422)

@tool("workflow.save","按照标准创建或更新工作流。最多 12 步，支持 manual、daily（北京时间 HH:MM）或 event（本人指定写操作）。参数可引用 $input.字段 或 $step.1.id。",True,EDIT)
def save_workflow(c,name:Title,spec_id:Identifier,spec_revision:Revision,
                  steps:Annotated[list[Step],Field(min_length=1,max_length=12)],
                  trigger_type:Literal['manual','daily','event']='manual',trigger_arg:Label='',
                  enabled:bool=False,id:Identifier|None=None,revision:Revision|None=None):
    s=get_spec(c,spec_id);check_version(s,spec_revision)
    data=[x.model_dump() for x in steps]
    require(len(dump(data))<=32000,"工作流定义过长",422)
    confidential(dump(data));validate_steps(c,s,data)
    require(any(x['tool']!='approve' for x in data),"至少选择一个工具",422)
    if trigger_type=='daily':
        require(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",trigger_arg) and not s["required"],"每日执行要填写 HH:MM，且参数应直接填在步骤中",422)
    if trigger_type=='event':
        require(trigger_arg in TOOLS and TOOLS[trigger_arg].write and c.can(trigger_arg),"事件来源必须是本人的写操作",422)
        require(set(s['required'])<={'id','event'},"事件触发仅能提供 id 和 event 两个输入",422)
    row=dict(name=name,spec=spec_id,spec_rev=spec_revision,steps=dump(data),trigger_type=trigger_type,
             trigger_arg=trigger_arg,enabled=enabled,last_event=scalar(c.db,"SELECT COALESCE(max(seq),0) FROM audit"),updated=now())
    if id:
        old=flow(c,id);check_version(old,revision)
        update(c.db,'workflows',id,dict(row,revision=revision+1))
    else:
        id=key('wf_')
        insert(c.db,"workflows",dict(row,id=id,owner=c.uid,revision=1))
    bind(c,id)
    return dict(id=id,revision=flow(c,id)['revision'])
@tool("workflow.list","查看本人流程、运行记录与等待确认的节点。")
def workflows(c):
    items=[decoded(r,"steps") for r in rows(c.db,"SELECT * FROM workflows WHERE owner=? ORDER BY updated DESC",(c.uid,))]
    runs=[decoded(r,'timeline','inputs') for r in rows(c.db,"""SELECT * FROM runs WHERE owner=? AND
        (status IN ('waiting','running','queued') OR id IN
          (SELECT id FROM runs WHERE owner=? ORDER BY started DESC,rowid DESC LIMIT 80))
        ORDER BY started DESC,rowid DESC""",(c.uid,c.uid))]
    return dict(items=items,runs=runs)

def enqueue(c,f,reason,inputs,event_key=None):
    spec=get_spec(c,f["spec"]);check_version(spec,f['spec_rev'])
    validate_steps(c,spec,f['steps'])
    require(all(k in inputs and inputs[k] not in ('',None) for k in spec["required"]),"未填写标准要求的输入",422)
    require(len(dump(inputs))<=12000,"输入过长",422)
    confidential(dump(inputs))
    require(scalar(c.db,"SELECT count(*) FROM runs WHERE owner=? AND started>? ",(c.uid,now()-3600))<120,"每小时工作流上限已达",429)
    rid=key("run_")
    insert(c.db,'runs',dict(id=rid,workflow=f['id'],owner=c.uid,reason=reason,status='queued',cursor=0,spec_rev=f['spec_rev'],
           flow_rev=f['revision'],timeline="[]",started=now(),updated=now(),inputs=dump(inputs),event_key=event_key))
    insert(c.db,'run_plans',dict(id=rid,workflow_name=f["name"],spec_name=spec['name'],
          objective=spec["objective"],rules=spec["rules"],steps=dump([x["tool"] for x in f['steps']])))
    bind(c,rid)
    update(c.db,'workflows',f['id'],dict(last_fired=now()))
    return dict(id=rid,status="queued")

@tool("workflow.run","运行一次自己的工作流。流程会在人工复核点暂停。",True,EDIT)
def launch(c,id:Identifier,inputs:dict[str,Any]={}):
    return enqueue(c,flow(c,id),"manual",inputs)
def bound_context(db,r):
    user=found(one(db,"SELECT * FROM users WHERE id=? AND active=1",(r["owner"],)))
    c=Context(db,user,'loop')
    c.scopes=sorted(check_binding(c,r["id"])&check_binding(c,r['workflow']))
    c.need("workflow.run")
    f=flow(c,r['workflow']);s=get_spec(c,f['spec'])
    check_version(f,r['flow_rev']);check_version(s,r['spec_rev'])
    validate_steps(c,s,f["steps"])
    return c,f,s

def step_args(r,step):
    outputs={x['step']:x['output'] for x in parsed(r['timeline']) if 'output' in x}
    return resolve(step['args'],parsed(r['inputs']),outputs)

def plan_for_gate(c,r):
    """Resolve the exact next operation without calling its handler or persisting its contents."""
    effective,f,s=bound_context(c.db,r)
    gate=r['cursor']
    require(gate<len(f["steps"]) and f["steps"][gate]['tool']=="approve","当前步骤无需复核",409)
    plan=dict(run=r['id'],cursor=gate,flow_rev=f['revision'],spec_rev=s['revision'],operation=None)
    if gate+1<len(f["steps"]):
        step=f['steps'][gate+1]
        name=step['tool']
        action=plan['operation']=dict(name=name,note=step['note'],write=False)
        if name!='approve':
            t=TOOLS[name]
            values=t.validator(step_args(r,step))
            action.update(write=t.write,args=values,description=t.description)
            if t.write:
                require(name in ('project.progress','project.item.add'),"尚未提供此写入的复核预览")
                proj=projects.project(effective,values.get('project_id') or values.get('id'))
                action['revision']=proj['revision']
                if c.can("project.get") and effective.can("project.get"):
                    action["before"]={k:proj[k] for k in ("id","title","progress","status","as_of","revision")}
                if name=='project.progress':
                    check_version(proj,values['revision'])
                    require(values['as_of'],"请填写记录日期",422)
                    projects.dates(values['as_of'],"")
                else:
                    projects.item_values(effective,**{k:v for k,v in values.items() if k!='project_id'})
    return {**plan,"proof":digest(dump(plan))}

def review_info(c,id):
    require(c.channel=="web")
    c.need("workflow.list")
    r=found(one(c.db,"SELECT * FROM runs WHERE owner=? AND id=?",(c.uid,id)))
    saved=one(c.db,"SELECT * FROM run_plans WHERE id=?",(id,))
    if saved:saved=decoded(saved,"steps")
    result=dict(id=id,cursor=r['cursor'],status=r['status'],plan=saved)
    if r['status']=='waiting' and c.can("workflow.review"):
        try:result['preview']=plan_for_gate(c,r)
        except Problem as e:result['blocked']=e.detail
    return result

@tool("workflow.review","人工复核必须由登录网页的流程负责人核对解析后的参数，可批准下一步或停止执行。",True,EDIT,web_only=True)
def review(c,id:Identifier,approve:bool,note:Note="",proof:Annotated[str,Field(pattern='^[0-9a-f]{64}$')]|None=None):
    require(c.channel=="web","请由负责人在网页端确认")
    r=found(one(c.db,"SELECT * FROM runs WHERE owner=? AND id=?",(c.uid,id)))
    require(r['status']=='waiting' or (not approve and r['status']=='queued'),"状态已更新，请刷新",409)
    confidential(note)
    entry=dict(time=now(),action='approved' if approve else 'declined',note=note,step=r['cursor']+1)
    if approve:
        c.need("workflow.list")
        proposal=plan_for_gate(c,r)
        require(proof and proof==proposal['proof'],"待执行内容有变化，请重新核对",409)
        entry['proof']=proof
        action=proposal["operation"]
        if action and action["write"]:entry["project_revision"]=action["revision"]
    trail=parsed(r["timeline"]);trail.append(entry)
    update(c.db,'runs',id,dict(cursor=r['cursor']+1,status='queued' if approve else 'stopped',updated=now(),timeline=dump(trail)))
    return dict(id=id,approved=approve)

def resolve(x,inputs,outputs,depth=0):
    require(depth<=12,"参数嵌套过深",422)
    if isinstance(x,str):
        if x.startswith('$input.'):return found(inputs.get(x[7:]),"缺少步骤所需输入")
        if m:=re.fullmatch(r"\$step\.([1-9]\d?)\.([a-zA-Z0-9_]+)",x):
            return found(outputs.get(int(m[1]),{}).get(m[2]),"前序步骤没有此输出")
    if isinstance(x,list):return [resolve(v,inputs,outputs,depth+1) for v in x]
    if isinstance(x,dict):return {k:resolve(v,inputs,outputs,depth+1) for k,v in x.items()}
    return x

def execute(db,rid):
    # A single worker claims one step at a time. Writes and receipts share one transaction.
    with transaction(db):
        r=one(db,"SELECT * FROM runs WHERE id=? AND status='queued'",(rid,))
        if not r:return
        update(db,"runs",rid,dict(status='running',updated=now()))
    trail=parsed(r['timeline'])
    try:
        c,f,s=bound_context(db,r)
        n=r['cursor']
        if n>=len(f['steps']):
            update(db,"runs",rid,dict(status='done',updated=now()));return
        step=f['steps'][n];tool=step['tool']
        entry=dict(step=n+1,action=tool,time=now(),note=step['note'])
        if tool=='approve':
            trail.append(entry)
            update(db,"runs",rid,dict(timeline=dump(trail),status='waiting',updated=now()));return
        args=step_args(r,step)
        with transaction(db) if TOOLS[tool].write else contextlib.nullcontext():
            if TOOLS[tool].write:
                c,f,s=bound_context(db,r)
                Context(db,c.user).need("workflow.review")
                require(trail and trail[-1].get('action')=='approved' and trail[-1].get('step')==n,"缺少对应的人工复核",409)
                proposal=plan_for_gate(c,dict(r,cursor=n-1))
                require(proposal['proof']==trail[-1].get('proof'),"复核后项目或权限发生变化，请重新运行",409)
            result=dispatch(c,tool,args,rid+'-'+str(n))
            # Keep run history compact and skip raw content that may later be withdrawn.
            entry["output"]={k:v for k,v in result.items() if k in ('id','revision','total','status','progress','version') and isinstance(v,(str,int))}
            if 'items' in result:
                entry['output']['count']=len(result['items'])
                entry['output']['ids']=[v['id'] for v in result['items'][:20] if isinstance(v,dict) and 'id' in v]
            trail.append(entry)
            update(db,"runs",rid,dict(status='done' if n+1==len(f['steps']) else 'queued',cursor=n+1,timeline=dump(trail),updated=now()))
    except Exception as e:
        trail.append(dict(time=now(),action="failed",note=e.detail if isinstance(e,Problem) else '服务执行未完成'))
        update(db,'runs',rid,dict(status='failed',updated=now(),timeline=dump(trail)))

def tick(db):
    local=datetime.now(timezone(timedelta(hours=8)))
    with transaction(db):
        db.execute("UPDATE runs SET status='queued' WHERE status='running' AND updated<?",(now()-360,))
        for item in rows(db,"SELECT * FROM workflows WHERE enabled=1 AND trigger_type<>'manual'"):
            f=decoded(item,'steps')
            if f['trigger_type']=='daily' and local.strftime('%H:%M')!=f['trigger_arg']:continue
            user=one(db,"SELECT * FROM users WHERE id=? AND active=1",(f['owner'],))
            if not user or now()-user["verified"]>86400:continue
            c=Context(db,user,'loop')
            try:
                c.scopes=sorted(check_binding(c,f['id']))
                c.need("workflow.run")
                if f["trigger_type"]=="event":
                    events=rows(db,"""SELECT seq,target FROM audit WHERE uid=? AND action=? AND channel IN ('web','mcp')
                        AND result='ok' AND seq>? ORDER BY seq LIMIT 10""",(c.uid,f["trigger_arg"],f['last_event']))
                    for e in events:
                        enqueue(c,f,'event',dict(id=e['target'],event=f['trigger_arg']),"evt-"+str(e['seq']))
                        update(db,'workflows',f['id'],dict(last_event=e['seq']))
                else:
                    ek=local.strftime('%Y%m%d')
                    if not scalar(db,"SELECT 1 FROM runs WHERE workflow=? AND event_key=?",(f["id"],ek)):enqueue(c,f,"daily",{},ek)
            except Problem as e:
                audit(c,'workflow.blocked','error:'+str(e.status),f['id'])
                update(db,"workflows",f['id'],dict(enabled=0))
    for rec in rows(db,"SELECT id FROM runs WHERE status='queued' ORDER BY updated LIMIT 5"):execute(db,rec['id'])
