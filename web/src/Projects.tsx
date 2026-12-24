import ComputeAssist from "./ComputeAssist"
import {useEffect,useState} from "react"
import {ArrowRight,CalendarDays,CalendarPlus,ChevronLeft,ChevronRight,ClipboardCheck,FileText,Folder,FolderOpen,GanttChart,LayoutGrid,Link2,MapPin,PanelsTopLeft,PencilLine,Plus,UserRound,UsersRound,Timer,Layers,ExternalLink,Check,CalendarClock} from "lucide-react"
import {Btn,call,changeParams,cls,CopyBtn,Empty,External,Feedback,Field,formVals,linkTo,Obj,param,publicPath,SearchBox,Sheet,Status,Tabs,textDate,useApp,useAction,useDebounce,useTool,Pager,fmt,can,bytes,day,IconBtn} from "./lib"
import {ProjectBadge,projectStates} from "./ProjectBadge"
import {Download,History} from "lucide-react"
import {useLoad} from "./lib"
import "./projects.css"
import {ScheduleImport} from "./ScheduleImport"

const kinds:Obj={event:'公共日程',milestone:'里程碑',staff:'人员投入',resource:'项目资源'}
const icons:Obj={event:CalendarDays,milestone:ClipboardCheck,staff:UsersRound,resource:Folder}
const statuses:Obj={planned:'计划',recorded:'已记录',cancelled:'已取消'}
function projectDate(p:Obj){return p.start?day(p.start)+(p.end&&p.end!==p.start?' 至 '+day(p.end):''):'日期未记录'}
function ProjectEditor({project:p,close,saved}:{project?:Obj,close:()=>void,saved:(id:string)=>void}){
  const action=useAction()
  return <Sheet title={p?"编辑项目":"登记项目"} modal onClose={close}>
    <form className="stack" onSubmit={e=>{e.preventDefault();const v=formVals(e.currentTarget)
      action.run(()=>call(p?"project.update":"project.create",{...v,progress:v.progress===""?null:+v.progress,...p?{id:p.id,revision:p.revision}:{}}),r=>saved(r.id))
    }}>
      <Field label="项目名称"><input required maxLength={140} name="title" defaultValue={p?.title}/></Field>
      <div className="cols-2"><Field label="负责人"><input name="owner" maxLength={100} defaultValue={p?.owner}/></Field>
      <Field label="状态"><select name="status" defaultValue={p?.status||"planned"}>{Object.keys(projectStates).map(k=><option value={k} key={k}>{projectStates[k]}</option>)}</select></Field></div>
      <div className="cols-2"><Field label="开始日期"><input name="start" type="date" defaultValue={p?.start}/></Field><Field label="结束日期"><input name="end" type="date" defaultValue={p?.end}/></Field></div>
      <div className="cols-2"><Field label="进度（%）" hint="无明确进度时留空"><input type="number" min={0} max={100} name="progress" defaultValue={p?.progress??""}/></Field>
        <Field label="记录截至"><input type="date" name="as_of" defaultValue={p?.as_of||textDate(Date.now())}/></Field></div>
      <Field label="项目说明"><textarea name="description" defaultValue={p?.description} maxLength={4000} rows={4}/></Field>
      <div className="actions"><Btn onClick={close}>取消</Btn><Btn type="submit" tone="primary" loading={action.busy}>保存项目</Btn></div>
    </form>
  </Sheet>
}
function ItemEditor({project:p,item,close,saved}:{project:Obj,item:Obj,close:()=>void,saved:()=>void}){
  const action=useAction(),[kind,K]=useState(item.kind||'event')
  const [allDay,A]=useState(!item.start||item.start.length===10)
  return <Sheet title={item.id?"编辑记录":"新增项目记录"} subtitle={p.title} modal onClose={close}>
    <form className="stack" onSubmit={e=>{
      e.preventDefault();const v=formVals(e.currentTarget)
      action.run(()=>call(item.id?'project.item.update':'project.item.add',{...v,kind,hours:kind==='staff'&&v.hours?+v.hours:null,
        ...item.id?{id:item.id,revision:item.revision}:{project_id:p.id}}),saved)
    }}>
      {!item.id&&<Tabs compact items={Object.keys(kinds).map(k=>[k,kinds[k]] as [string,string])} active={kind} choose={K}/>}
      <Field label={kind==='staff'?'承担的工作':kinds[kind]+'名称'}><input name="title" required maxLength={140} defaultValue={item.title}/></Field>
      <div className="cols-2">
        <Field label={kind==='staff'?'人员':'参与人'}><input name="person" required={kind==='staff'} maxLength={100} defaultValue={item.person}/></Field>
        <Field label="记录状态"><select name="status" defaultValue={item.status||'planned'}>{Object.entries(statuses).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></Field>
      </div>
      <label className="check"><input type="checkbox" checked={allDay} onChange={e=>A(e.target.checked)}/>按日期记录，不填时刻</label>
      <div className="cols-2" key={String(allDay)}>
        {['start','end'].map((t,i)=><Field label={(i?'结束':'开始')+(allDay?'日期':'时间 · 北京')} key={t}>
          <input name={t} required={!i&&['event','milestone'].includes(kind)} type={allDay?'date':'datetime-local'} defaultValue={item[t]?(allDay?item[t].slice(0,10):item[t].length===10?item[t]+'T09:00':item[t]):''}/>
        </Field>)}
      </div>
      {kind==='staff'&&<Field label="投入人时" hint="没有确认工时时留空，不根据会议时长推算。"><input name="hours" type="number" min=".01" step=".01" defaultValue={item.hours}/></Field>}
      <Field label="关联资料编号（选填）"><input name="source" maxLength={100} defaultValue={item.source} placeholder="知识库资料编号"/></Field>
      <Field label="资料地址（选填）"><input type="url" name="url" maxLength={500} placeholder="https://" defaultValue={item.url}/></Field>
      <Field label="说明"><textarea name="note" maxLength={4000} defaultValue={item.note}/></Field>
      <div className="actions"><Btn onClick={close}>取消</Btn><Btn type="submit" loading={action.busy} tone="primary">保存记录</Btn></div>
    </form>
  </Sheet>
}

const labels:Obj={owner:'负责人',title:'标题',kind:'类型',start:'开始',end:'结束',person:'人员',status:'状态',as_of:'记录日期',progress:'进度',hours:'投入',description:'项目说明',source:'资料来源',url:'资源链接',note:'备注'}
const channels:Obj={web:'网页',loop:'工作流',mcp:'MCP',import:'资料归档'}
const actions:Obj={create:'登记项目',update:'修改基本信息',progress:'更新进度',add_item:'新增记录',edit_item:'修改记录',bind_ref:'关联任务标识',baseline:'首次归档'}
function display(k:string,v:any,item:boolean){
  if(v==null||v==='')return '未填'
  if(k==='status')return (item?statuses:projectStates)[v]||v
  if(k==='kind')return kinds[v]||v
  return k==='progress'?v+'%':k==='hours'?v+' 人时':String(v).replace(/(\d)T(\d)/,'$1 $2')
}
function Revisions({id}:{id:string}){
  const [offset,O]=useState(0)
  const state=useTool('project.history',{id,offset,limit:12})
  return <div className="stack">
    <Feedback state={state} empty={!state.data?.total}/>
    {state.data?.items.map((v:Obj)=><section key={v.revision} className="project-record">
      <span className="record-icon"><History size={17}/></span>
      <div className="stack tight grow">
        <div className="spread wrap"><b>{actions[v.action]} · v{v.revision}</b><small>{textDate(v.happened,true)}</small></div>
        <small>{v.actor} · {channels[v.channel]||v.channel}</small>
        {v.changes.title?.[0]===v.changes.title?.[1]&&v.changes.title?.[1]&&<strong>{v.changes.title[1]}</strong>}
        {Object.entries(v.changes).map(([k,entry])=>{
          const diff=entry as any[]
          if(!diff.length)return <p key={k}>{labels[k]}已更新</p>
          if(diff[0]===diff[1])return null
          return <p key={k}>{labels[k]||k}　{!['baseline','create','add_item'].includes(v.action)&&display(k,diff[0],!!v.item)+' → '}{display(k,diff[1],!!v.item)}</p>
        })}
        {!Object.keys(v.changes).length&&<small>此次保存没有更改字段</small>}
      </div>
    </section>)}
    <Pager offset={offset} limit={12} total={state.data?.total||0} onPage={O}/>
  </div>
}
function Detail({id,close,refresh}:{id:string,close:()=>void,refresh:()=>void}){
  const {me,toast}=useApp()
  const [edit,E]=useState(false)
  const [active,G]=useState("timeline")
  const [item,I]=useState<Obj>()
  const data=useTool('project.get',{id}),p=data.data
  const [planning,N]=useState(!!param('schedule_doc'))
  const mayImport=['project.plan','project.get','project.calendar','project.extract'].every(n=>can(me,n))
  function closePlan(){N(false);changeParams({schedule_doc:''})}
  function saved(){E(false);I(undefined);data.refresh();refresh();toast('项目已保存')}
  const items:Obj[]=(p?.items||[]).filter((x:Obj)=>active==='timeline'?['event','milestone'].includes(x.kind):x.kind===active)
  const count=(types:string[])=>p?.items.filter((x:Obj)=>types.includes(x.kind)).length
  return <Sheet title={p?.title||"查看项目"} subtitle="项目信息中心" onClose={close} wide>
    <Feedback state={data}/>
    {p&&<div className="stack">
      <div className="spread wrap"><div className="row"><ProjectBadge status={p.status}/>{p.progress!=null&&<strong>{p.progress}%</strong>}
        <small>记录截至 {p.as_of||textDate(p.updated)}</small></div>
      <div className="actions"><CopyBtn text={publicPath("project",{project:id})} label="复制链接"/>
      {can(me,"collab.list")&&<a className="btn soft" href={linkTo("work",{tab:"collab",project:id})}>智能体协作</a>}
      {mayImport&&<Btn icon={CalendarPlus} onClick={()=>N(true)}>导入执行清单</Btn>}
      {!data.loading&&<ComputeAssist feature="project" label="分析进度" source={{id,version:p.revision}}
        text={()=>[p.title,p.description,'进度 '+(p.progress??'未记录')+' · '+p.status,projectDate(p),
          ...p.items.map((i:Obj)=>[i.kind,i.title,i.start,i.end,i.status].filter(Boolean).join(' · '))].join('\n')}/>}
      {can(me,'project.update')&&<Btn icon={PencilLine} onClick={()=>E(true)}>编辑项目</Btn>}</div></div>
      <div className="project-facts">
        <span><CalendarDays size={16}/>{projectDate(p)}</span>
        <span><UserRound size={16}/>{p.owner||'未记录负责人'}</span>
      </div>
      <p className="literal">{p.description}</p>
      <div className="spread wrap">
        <Tabs items={[['timeline','日程与节点',count(['event','milestone'])],['staff','人员投入',count(['staff'])],['resource','项目资源',count(['resource'])],...(can(me,'project.history')?[['history','变更记录'] as [string,string]]:[])]} active={active} choose={G}/>
        {active!=='history'&&can(me,"project.item.add")&&<Btn icon={Plus} className="sm" tone="soft" onClick={()=>I({kind:active==='timeline'?'event':active})}>添加</Btn>}
      </div>
      {active==='history'?<Revisions key={p.revision} id={id}/>:!items.length&&<Empty title="暂无该类记录"/>}
      {items.map(i=>{const Icon=icons[i.kind];return <section key={i.id} className="project-record">
        <span className="record-icon"><Icon size={17}/></span>
        <div className="grow stack tight">
          <div className="spread"><strong>{i.kind==='staff'?i.person+' · ':''}{i.title}</strong>{can(me,'project.item.update')&&<IconBtn icon={PencilLine} title="修改记录" onClick={()=>I(i)}/>}</div>
          <div className="actions"><Status tone={i.status==='cancelled'?'red':''}>{statuses[i.status]}</Status>
            {i.start&&<small>{projectDate(i)}</small>}{i.kind!=='staff'&&i.person&&<small>{i.person}</small>}{i.kind==='staff'&&<small>{i.hours!=null?i.hours+' 人时':'工时未记录'}</small>}</div>
          {i.note&&<p>{i.note}</p>}
          <div className="actions">{i.source&&<a className="link" href={linkTo("kb",{doc:i.source})}><BookIcon/>核对原始资料<ArrowRight size={13}/></a>}
          {i.url&&<External href={i.url}>打开资源</External>}</div>
        </div>
      </section>})}
      {edit&&<ProjectEditor project={p} close={()=>E(false)} saved={saved}/>}
      {planning&&mayImport&&<ScheduleImport project={p} source={param('schedule_doc')} close={closePlan} saved={()=>{closePlan();saved()}}/>}
      {item&&<ItemEditor project={p} item={item} close={()=>I(undefined)} saved={saved}/>}
    </div>}
  </Sheet>
}
const BookIcon=()=> <FileText size={14}/>
const localDate=(d:Date)=>d.toLocaleDateString('sv-SE')
const dayKey=(s:string)=>s.slice(0,10)
function Calendar({open,tick}:{open:(id:string)=>void,tick:number}){
  const [focus,F]=useState(()=>{
    const v=param('date')
    return /^\d{4}-\d{2}-\d{2}$/.test(v)&&localDate(new Date(v+'T12:00:00'))===v?v:textDate(Date.now())
  })
  const date=new Date(focus+'T12:00:00'),year=date.getFullYear(),month=date.getMonth()
  const top=new Date(year,month,1),shift=(top.getDay()+6)%7
  const days=Array.from({length:42},(_,i)=>new Date(year,month,1-shift+i))
  const start=localDate(days[0]),end=localDate(days[41])
  const r=useLoad(async()=>{
    const out=await call('project.calendar',{start,end,limit:100})
    while(out.items.length<out.total){
      const page=await call('project.calendar',{start,end,limit:100,offset:out.items.length})
      if(!page.items.length)break
      out.items.push(...page.items)
    }
    return out
  },[start,end,tick])
  const any=useTool('project.calendar',{order:"desc",limit:8})
  const events:Obj[]=r.data?.items||[]
  const matches=(day:string)=>events.filter(i=>dayKey(i.start)<=day&&dayKey(i.end||i.start)>=day)
  const chosen=matches(focus)
  function jump(d:Date){const v=localDate(d);F(v);changeParams({date:v})}
  function move(n:number){jump(new Date(year,month+n,1))}
  const today=textDate(Date.now())
  return <div className="cal-layout">
    <div className="panel big-cal">
      <div className="panel-head"><div className="row"><h2>{year} 年 {month+1} 月</h2><IconBtn title="上个月" icon={ChevronLeft} onClick={()=>move(-1)}/><IconBtn title="下个月" icon={ChevronRight} onClick={()=>move(1)}/></div>
        <Btn className="sm" onClick={()=>jump(new Date(today+'T12:00:00'))}>今天</Btn></div>
      <div className="cal-grid cal-head">{'一二三四五六日'.split('').map(x=><div key={x}>周{x}</div>)}</div>
      <div className="cal-grid">{days.map((d,i)=>{
        const value=localDate(d),items=matches(value)
        return <button key={value} className={cls(d.getMonth()!==month&&"outside",focus===value&&"focus",value===today&&"now")} onClick={()=>jump(d)} aria-label={value+'，'+items.length+' 条安排'}>
          <strong>{d.getDate()}</strong>{items.slice(0,2).map(it=><span key={it.id} className="truncate">{it.title}</span>)}{items.length>2&&<small>+{items.length-2}</small>}
        </button>})}
      </div>
      <div className="spread wrap calendar-export"><small>下载本月安排的副本，后续变动请回到此处核对。</small>
      <a className="btn sm" href={'/files/calendar/'+focus.slice(0,7)} download><Download size={14}/>导出本月 ICS</a></div>
    </div>
    <div className="stack">
      <div className="panel padded"><h3>{month+1} 月 {date.getDate()} 日</h3><Feedback state={r} empty={!chosen.length}><Empty title="当天暂无安排" icon={CalendarClock}/></Feedback>
        {chosen.map(i=><button key={i.id} className="agenda-line" onClick={()=>open(i.project)}><strong>{i.title}</strong><small>{i.project_title}</small><small>{day(i.start)}　{statuses[i.status]}</small></button>)}
      </div>
      <div className="panel padded"><h3>已记录日程</h3>
        <Feedback state={any} empty={!any.data?.total}/>
        {any.data?.items.map((r:Obj)=><button key={r.id} className="agenda-line" onClick={()=>jump(new Date(dayKey(r.start)+'T12:00:00'))}><small>{projectDate(r)}</small><strong>{r.title}</strong></button>)}
      </div>
    </div>
  </div>
}

export default function Projects(){
  const {me}=useApp()
  const [tab,T]=useState(['calendar','staff'].includes(param('tab'))?param('tab'):'board')
  const [current,C]=useState(param("project"))
  const [query,Q]=useState(""),q=useDebounce(query),[filter,F]=useState("")
  const [create,E]=useState(false),[tick,S]=useState(0)
  const [o,O]=useState(0)
  const data=useTool("project.list",{q,status:filter||null,limit:50,offset:o})
  const projects:Obj[]=data.data?.items||[]
  function open(id:string){C(id);changeParams({project:id})}
  function saved(){S(tick+1);data.refresh()}
  return <div className="projects">
    <div className="heading"><div><h1>项目与日程</h1><p>按最新记录查看团队投入、项目资料与公共安排。</p></div>
      <div className="actions">{can(me,"project.create")&&<Btn tone="primary" icon={Plus} onClick={()=>E(true)}>登记项目</Btn>}</div>
    </div>
    {param('schedule_doc')&&!current&&<div className="note spread wrap">请选择要核对排期的项目。当前资料不会直接写入日程。<Btn onClick={()=>location.assign('./')}>取消导入</Btn></div>}
    <div className="spread wrap project-toolbar">
      <Tabs compact active={tab} items={[["board","项目看板"],["calendar","公共日历"],["staff","人员投入"]]} choose={x=>{T(x);changeParams({tab:x})}}/>
      {tab!=="calendar"&&<div className="filters row"><SearchBox value={query} onChange={v=>{Q(v);O(0)}} placeholder="查找项目或负责人"/><select value={filter} aria-label="项目状态" onChange={e=>{F(e.target.value);O(0)}}><option value="">全部状态</option>{Object.entries(projectStates).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></div>}
    </div>
    {tab==="calendar"?<Calendar key={tick} open={open} tick={tick}/>:<>
      <Feedback state={data} empty={!projects.length}><Empty icon={FolderOpen} title="这里还没有项目" hint="可由有权限的成员通过 MCP 登记，也可在此直接录入。"/></Feedback>
      {tab==='board'?<div className="project-grid">{projects.map(p=>{
        const staff=p.items.filter((i:Obj)=>i.kind==='staff'&&i.status!=='cancelled')
        const due=p.items.filter((i:Obj)=>!!i.start&&i.status!=='cancelled').at(-1)
        return <button className="panel project-card" key={p.id} onClick={()=>open(p.id)}>
          <div className="spread"><ProjectBadge status={p.status}/><small>截至 {p.as_of||textDate(p.updated)}</small></div>
          <h2>{p.title}</h2><p className="clamp">{p.description||"尚未填写项目说明"}</p>
          {p.progress!=null?<div className="row progress"><progress value={p.progress} max={100}/>{p.progress}%</div>:<div className="row date-hint"><CalendarDays size={15}/>{projectDate(p)}</div>}
          <div className="spread project-card-bottom">
            <span className="row tight"><UsersRound size={15}/>{staff.length?staff.length+' 条分工':'未记录分工'}</span>
            <span className="row tight"><Folder size={15}/>{p.items.filter((x:Obj)=>x.kind==='resource').length} 份资源</span><ArrowRight size={16}/>
          </div>
        </button>})}</div>:<div className="panel people-list">
        {projects.map(p=><section key={p.id}><button className="spread" onClick={()=>open(p.id)}><h3>{p.title}</h3><ArrowRight size={16}/></button>
          {p.items.filter((i:Obj)=>i.kind==='staff').map((i:Obj)=><div className="person-rec" key={i.id}><span><UserRound size={16}/>{i.person}</span><span>{i.title}</span><span>{i.hours==null?'工时待核':i.hours+' 人时'}</span><Status>{statuses[i.status]}</Status></div>)}
          {!p.items.some((i:Obj)=>i.kind==='staff')&&<small>尚未记录具体分工</small>}</section>)}
      </div>}
      <Pager offset={o} limit={50} total={data.data?.total||0} onPage={O}/>
    </>}
    {current&&<Detail id={current} close={()=>open('')} refresh={saved}/>}
    {create&&<ProjectEditor close={()=>E(false)} saved={id=>{E(false);saved();open(id)}}/>}
  </div>
}
