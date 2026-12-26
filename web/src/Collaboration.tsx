import {useCallback,useEffect,useState} from "react"
import {ArrowLeft,ArrowRight,ChevronRight,FilePlus2,FolderKanban,Network,Plus,RefreshCw,Search,Settings2} from "lucide-react"
import {Btn,call,can,changeParams,Empty,Heading,Pager,param,textDate,useApp,useDebounce,useLoad} from "./lib"
import {co,readTask,roles,type Entry,type Page,type Task,type TaskRow,type View,type Selection} from "./co"
import CoDetail,{Badge,views} from "./CoDetail"
import type {Op} from "./CoDecision"
import CoPlan from "./CoPlan"
import CoImport from "./CoImport"
import {useVisibleTask} from "./Receiver"
import "./collab.css"

type Panel={memory?:Selection,mode:"create"|"settings"|"import"|"revise",project?:string,source?:string,version?:number}
type Dialog={mode:Op|"work",slot?:Entry}
const limit=20
function viewFromUrl(){
  const v=param("view") as View
  return views.includes(v)?v:"tasks"
}
function start():Panel|undefined{
  const book=param("book"),head=Number(param("head")),parts=param("parts").split(",").map(Number)
  if(/^bk_[a-f0-9]{20}$/.test(book)&&Number.isSafeInteger(head)&&head>0&&parts.length<=24&&
    parts.every(n=>Number.isSafeInteger(n)&&n>0)&&new Set(parts).size===parts.length)
      return {mode:"create",memory:{id:book,head,parts},project:param("project")}
  const source=param("source")
  if(source)return {mode:"create",source,project:param("project"),version:Number(param("version"))||undefined}
}
export default function Collaboration(){
  const {me,toast}=useApp()
  const [job,setJob]=useState(param("job")),[view,choose]=useState(viewFromUrl)
  const [project,filter]=useState(param("project")),[offset,skip]=useState(0),[query,search]=useState("")
  const [panel,open]=useState<Panel|undefined>(start)
  const [dialog,display]=useState<Dialog>()
  const [offline,disconnect]=useState(!navigator.onLine)
  const q=useDebounce(query), blocked=!!(panel||dialog)
  const list=useLoad(()=>co<Page<TaskRow>&{enabled:boolean}>("list",{project:project||undefined,q,offset,limit}),[project,q,offset,job],!job)
  const heading=useLoad(()=>call("project.get",{id:project}),[project],!!project&&!job)
  const record=useLoad(()=>readTask(job,me.id),[job],!!job)
  const task=record.data?.id===job?record.data:undefined
  useVisibleTask(task?.id,task?.revision)
  const reload=job?record.refresh:list.refresh
  const scroll=useCallback(()=>{window.scrollTo(0,0);document.querySelector(".page")?.parentElement?.scrollTo(0,0)},[])
  const close=()=>{open(undefined);changeParams({source:"",version:"",book:"",head:"",parts:""});reload()}
  const select=(id:string)=>{
    open(undefined);display(undefined);choose("tasks")
    const url=new URL(location.href)
    for(const k of ["book","head","parts"])url.searchParams.delete(k)
    url.searchParams.delete("source");url.searchParams.delete("version");url.searchParams.delete("view")
    if(id)url.searchParams.set("job",id)
    else url.searchParams.delete("job")
    if(id!==job)history.pushState({},"",url)
    else reload()
    setJob(id);scroll()
  }
  const navigate=(v:View)=>{choose(v);changeParams({view:v})}
  useEffect(()=>{
    function pop(){open(undefined);display(undefined);setJob(param("job"));choose(viewFromUrl());filter(param("project"))}
    function focus(){if(!blocked&&!document.hidden&&navigator.onLine)reload()}
    function online(){disconnect(false);focus()}
    function lost(){disconnect(true)}
    const timer=setInterval(focus,45000)
    window.addEventListener("popstate",pop);window.addEventListener("focus",focus)
    window.addEventListener("online",online);window.addEventListener("offline",lost)
    window.addEventListener("pageshow",focus)
    return ()=>{
      clearInterval(timer);window.removeEventListener("popstate",pop);window.removeEventListener("focus",focus)
      window.removeEventListener("online",online);window.removeEventListener("offline",lost)
      window.removeEventListener("pageshow",focus)
    }
  },[blocked,reload])
  const mayCreate=can(me,"collab.confirm")&&can(me,"collab.preview")&&can(me,"collab.directory")
  const action=mayCreate&&<Btn tone="primary" icon={Plus} disabled={offline||list.data?.enabled===false} onClick={()=>open({mode:"create",project})}>新建协作</Btn>
  return <div className="co co-main">
    {offline&&<p className="co-error" role="alert">连接中断。当前信息可能已过时，请恢复网络后核对最新状态。</p>}
    {job?<div className="co-stack">
      <div className="co-row">
        <Btn icon={ArrowLeft} tone="quiet" onClick={()=>select("")}>全部协作</Btn>
        <div className="co-tools"><small>{record.loading?"正在核对…":task&&"核对于 "+textDate(task.server_time,true)}</small>
          <Btn icon={RefreshCw} onClick={reload} disabled={record.loading||offline}>刷新</Btn></div>
      </div>
      {record.error?<Empty title="无法读取此协作" hint={record.error} action={<Btn onClick={reload}>重新核对</Btn>}/>:
        task?<><h1>{task.title}</h1>
          <CoDetail key={task.id+"."+task.revision} task={task} navigate={navigate} view={view} scroll={scroll}
            revise={()=>open({mode:"revise"})} reload={reload} dialog={dialog} disconnected={offline}
            show={(mode,slot)=>display(mode?{mode,slot}:undefined)}/></>:<p role="status">正在核对最新授权和交付记录…</p>}
    </div>:<>
      <Heading title="智能体协作" sub="把会话交给指定成员，按同一版要求复核两份成果。">
        {can(me,"collab.configure")&&<Btn icon={Settings2} onClick={()=>open({mode:"settings",project})}>项目设置</Btn>}
        {can(me,"collab.capture")&&<Btn icon={FilePlus2} onClick={()=>open({mode:"import",project})}>录入会话</Btn>}
        {action}
      </Heading>
      {list.data?.enabled===false&&<p className="co-notice">已暂停新操作，现有授权可由负责人撤回。</p>}
      <section className="co-index">
        <div className="co-index-head co-row">
          <div className="co-tools"><h3>我的协作 <small>{list.data?.total??""}</small></h3>
            {project&&<button className="co-filter" onClick={()=>{filter("");skip(0);changeParams({project:""})}} aria-label="清除项目筛选">
              <FolderKanban size={14}/>{heading.data?.title||"当前项目"} ×</button>}</div>
          <div className="co-tools"><label className="co-search"><Search size={16}/><input aria-label="搜索协作或项目" type="search" maxLength={120} placeholder="搜索协作或项目" value={query}
            onChange={e=>{search(e.target.value);skip(0)}}/></label>
            <Btn icon={RefreshCw} tone="quiet" aria-label="刷新列表" disabled={list.loading} onClick={reload}/></div>
        </div>
        {list.error?<Empty title="协作列表暂不可用" hint={list.error} action={<Btn onClick={reload}>重新读取</Btn>}/>:
        !list.data?<p className="co-pad" role="status">加载中…</p>:
        !list.data.items.length?<Empty icon={Network} title={q?"未找到匹配的协作":"还没有协作任务"}
          hint={q?"换个名称再试。":"负责人可以从一个项目和一段会话开始。已获委派的成员会在这里看到任务。"}
          action={q?<Btn onClick={()=>search("")}>清除搜索</Btn>:mayCreate?<Btn tone="soft" icon={ArrowRight} onClick={()=>open({mode:"create",project})} disabled={!list.data.enabled}>从会话开始</Btn>:undefined}/>:
        <>
          <div className="co-list co-head" aria-hidden="true"><span>协作与项目</span><span>我的角色</span><span>当前状态</span><span>更新时间</span><span/></div>
          {list.data.items.map(r=><button className="co-list" key={r.id} onClick={()=>select(r.id)}>
            <div><b>{r.title}</b><small>{r.project_title} · v{r.revision}{r.inactive?" · 已关闭授权":""}</small></div>
            <span>{roles[r.role]}</span><div><Badge value={r.display||r.effective}/></div>
            <small>{textDate(r.updated,true)}</small><ChevronRight size={16}/>
          </button>)}
        </>}
        {!!list.data&&list.data.total>limit&&<Pager offset={offset} limit={limit} total={list.data.total} onPage={skip}/>}
      </section>
    </>}
    {panel&&(panel.mode==="import"?<CoImport close={close} saved={id=>{
      if(mayCreate)open({mode:"create",project:panel.project,source:id})
      else{close();toast("可在上下文地图中查看私人记录")}
    }}/>:<CoPlan close={close} memory={panel.memory} open={select} project={panel.project} source={panel.source} version={panel.version}
      task={panel.mode==="revise"?task:undefined} settings={panel.mode==="settings"}/>)}
  </div>
}
