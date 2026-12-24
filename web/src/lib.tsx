import React,{createContext,createElement,useContext,useEffect,useRef,useState,useCallback} from "react"
import {ArrowRight,Check,ChevronRight,Copy,FileText,AlertCircle,LoaderCircle,X,Search,ArrowUpRight,BookOpen,Layers3,Network,Boxes,CalendarDays,Presentation,PanelsTopLeft,SlidersHorizontal,Workflow,Cpu,Keyboard,Inbox,Plus} from "lucide-react"
import type {LucideIcon} from "lucide-react"

export type Obj=Record<string,any>
export type Me={guide?:boolean,id:string,name:string,role:string,allowed:string[],csrf:string,expires:number,admin:boolean}
export type Choice={value:string,label:string}
export type Site="work"|"project"|"kb"|"case"|"context"|"ability"|"courses"|"mcp"|"compute"
const hostSite=(location.hostname.split('.')[0] in {work:1,project:1,kb:1,case:1,context:1,ability:1,courses:1,mcp:1}
  ?location.hostname.split('.')[0]:"work") as Site
export const site:Site=hostSite==='work'&&/^\/compute\/?$/.test(location.pathname)?'compute':hostSite
export const domains:Record<Site,{name:string,short:string,icon:LucideIcon,desc:string}>={
  work:{name:"工作台",short:"工作台",icon:PanelsTopLeft,desc:"工作与协作入口"},
  project:{name:"项目信息中心",short:"项目与日程",icon:CalendarDays,desc:"项目进度、资源与分工"},
  courses:{name:"课程运营中心",short:"课程运营",icon:Presentation,desc:"场次、互动与学员作业"},
  compute:{name:"算力中心",short:"算力中心",icon:Cpu,desc:"使用团队模型，查看人民币额度与个人密钥"},
  kb:{name:"知识库",short:"知识库",icon:BookOpen,desc:"原始资料、方法与听记"},
  case:{name:"案例库",short:"案例库",icon:Layers3,desc:"按任务与证据选案例"},
  context:{name:"上下文地图",short:"上下文地图",icon:Network,desc:"关联会话与交接记录"},
  ability:{name:"能力共享中心",short:"能力共享",icon:Boxes,desc:"技能、MCP 运营套件与开源项目"},
  mcp:{name:"MCP 管理后台",short:"MCP 管理",icon:SlidersHorizontal,desc:"工具、令牌与成员权限"}
}
export const roles:Obj={admin:"管理员",editor:"协作负责人",member:"成员"}
export const groups:Obj={collab:"智能体协作",kb:"知识库",case:"案例库",minutes:"钉钉听记",session:"会话",context:"上下文交接",canvas:"画布",topic:"主题画布",material:"文件素材",memory:"个人记忆",
  project:"项目",course:"课程",compute:"算力中心",skill:"Skill",connector:"连接器",oss:"开源项目",contest:"AI 大赛运营",catering:"餐饮行业",spec:"标准",workflow:"工作流"}
export const groupOf=(name:string)=>groups[name.split('.')[0]]??"其他"
export const param=(k:string)=>new URLSearchParams(location.search).get(k)||""
function encodeQuery(values:Obj){
  const query=new URLSearchParams()
  for(const [key,value] of Object.entries(values)){
    if(value==null||value===""||typeof value==="number"&&!Number.isFinite(value))continue
    query.set(key,String(value))
  }
  return query.toString()
}
export function linkTo(to:Site,query:Obj={}){
  const p=encodeQuery(query)
  const path=(to==='compute'?'/compute':'/')+(p?'?'+p:'')
  const target=to==='compute'?'work':to
  return target===hostSite?path:'https://'+target+'.team.example.test/sso/login?next='+encodeURIComponent(path)
}
export function changeParams(args:Obj){
  const url=new URL(location.href)
  Object.entries(args).forEach(([k,v])=>v?url.searchParams.set(k,v):url.searchParams.delete(k))
  history.replaceState({},'',url)
}
export const publicPath=(s:Site,args:Obj={})=>(s==="compute"?"https://work.team.example.test/compute?":"https://"+s+".team.example.test/?")+encodeQuery(args)
export const roleName=(me:Me)=>roles[me.role]
export const can=(me:Me,n:string)=>me.allowed.includes(n)
export const showCompute=(me:Me)=>me.admin||can(me,'compute.use')
export const shortName=(x:string)=>x.match(/[（(]([^）)]+)[）)]/)?.[1]||x.slice(0,16)
export const fmt=(n:number)=>Number(n||0).toLocaleString('zh-CN')
export function bytes(n:number){
  if(!n)return '0 B'
  const i=Math.min(3,Math.floor(Math.log(n)/Math.log(1024)))
  return Number((n/1024**i).toFixed(i>0?1:0))+' '+['B','KB','MB','GB'][i]
}
export const textDate=(n:number,withTime=false)=>{
  if(!n)return '—'
  const d=new Date(n<1e11?n*1000:n)
  return d.toLocaleDateString('sv-SE',{timeZone:"Asia/Shanghai"})+(withTime?' '+d.toLocaleTimeString('zh-CN',{timeZone:"Asia/Shanghai",hour12:false,hour:'2-digit',minute:'2-digit'}):'')
}
export const day=(v?:string)=>v?v.replace('T',' '):"日期待定"
export const chinaNow=()=>new Date(new Date().toLocaleString('en-US',{timeZone:'Asia/Shanghai'}))
export const formVals=(form:HTMLFormElement)=>Object.fromEntries(new FormData(form)) as Record<string,string>
export const idempotency=()=>crypto.randomUUID()
export const errText=(e:unknown)=>e instanceof Error?e.message:'操作未完成，请稍后再试'
export let session:Me|null=null
export function setMe(m:Me|null){session=m}
export async function api<T=any>(path:string,body?:Obj,mutate=false,requestKey?:string):Promise<T>{
  const headers:Record<string,string>={Accept:'application/json'}
  if(body!==undefined){
    headers['Content-Type']='application/json'
    headers['X-Edone-Csrf']=session?.csrf||''
    if(mutate)headers['Idempotency-Key']=requestKey||idempotency()
  }
  const r=await fetch('/api'+path,{method:body===undefined?'GET':'POST',headers,credentials:'same-origin',
    body:body===undefined?undefined:JSON.stringify(body)})
  if(r.status===401){if(path!='/me')window.dispatchEvent(new Event('edone-logout'));throw new Error('请重新登录')}
  const data=await r.json().catch(()=>({error:'服务暂时无法响应，请稍后重试'}))
  if(!r.ok)throw new Error(data.error||'请求失败')
  return data as T
}
export const call=<T=any,>(name:string,args:Obj={})=>api<T>('/tools/'+name,args,true)
export function useLoad<T=any>(fn:()=>Promise<T>,deps:unknown[]=[],enabled=true){
  const [state,set]=useState<{data?:T,error:string,loading:boolean}>({error:'',loading:enabled})
  const [tick,rev]=useState(0);const refresh=useCallback(()=>rev(v=>v+1),[])
  const latest=useRef(fn);latest.current=fn
  useEffect(()=>{
    let alive=true
    if(!enabled){set({loading:false,error:''});return}
    set(s=>({...s,error:'',loading:true}))
    latest.current().then(data=>{if(alive)set({data,loading:false,error:''})})
      .catch(e=>{if(alive)set({error:errText(e),loading:false})})
    return ()=>{alive=false}
  },[...deps,tick,enabled])
  return {...state,refresh}
}
export const useTool=(name:string,params:Obj={},enabled=true)=>useLoad(()=>call(name,params),[name,JSON.stringify(params)],enabled)
export function useDebounce<T>(value:T,delay=260){
  const [v,set]=useState(value)
  useEffect(()=>{const tm=setTimeout(()=>set(value),delay);return()=>clearTimeout(tm)},[value,delay])
  return v
}
export type Toast=(msg:string,kind?:"ok"|"err")=>void
export const Workspace=createContext<{me:Me,toast:Toast,command:(q?:string)=>void,help:()=>void}>({} as any)
export const useApp=()=>useContext(Workspace)
export function useAction(){
  const [busy,set]=useState(false)
  const {toast}=useApp()
  async function run<T>(fn:()=>Promise<T>,ok?:(v:T)=>void){
    if(busy)return
    set(true)
    try{const result=await fn();if(ok)ok(result);return result}
    catch(e){toast(errText(e),"err")}
    finally{set(false)}
  }
  return {busy,run}
}
export const cls=(...a:(string|boolean|undefined|null)[])=>a.filter(Boolean).join(' ')
export function IconBtn({title,icon:Icon,...p}:{title:string,icon:LucideIcon}&React.ButtonHTMLAttributes<HTMLButtonElement>){
  return <button type="button" title={title} aria-label={title} {...p} className={cls("icon-btn",p.className)}><Icon size={17}/></button>
}
export function Btn({icon:Icon,tone="plain",loading,children,...props}:{icon?:LucideIcon,tone?:"primary"|"plain"|"quiet"|"danger"|"soft",loading?:boolean}&React.ButtonHTMLAttributes<HTMLButtonElement>){
  return <button type="button" {...props} disabled={loading||props.disabled} className={cls("btn",tone,props.className)}>
    {loading?<LoaderCircle size={16} className="spin"/>:Icon&&<Icon size={16}/>}{children}</button>
}
export function CopyBtn({text,label="复制",className}:{text:string,label?:string,className?:string}){
  const {toast}=useApp()
  const [done,setDone]=useState(false)
  return <Btn className={className} icon={done?Check:Copy} onClick={async()=>{
    try{await navigator.clipboard.writeText(text);setDone(true);setTimeout(()=>setDone(false),1800)}
    catch{toast('浏览器未允许复制，请选中文字手动复制','err')}
  }}>{done?'已复制':label}</Btn>
}
export function Sheet({title,subtitle,children,onClose,wide=false,modal=false,footer,noClose=false}:{title:React.ReactNode,subtitle?:React.ReactNode,children:React.ReactNode,onClose:()=>void,wide?:boolean,modal?:boolean,footer?:React.ReactNode,noClose?:boolean}){
  const ref=useRef<HTMLDialogElement>(null)
  useEffect(()=>{
    const el=ref.current!;el.showModal()
    return()=>{el.close()}
  },[])
  return <dialog ref={ref} aria-label={typeof title=='string'?title:'详情'} className={cls("sheet",modal&&"modal",wide&&"wide")}
    onCancel={e=>{e.preventDefault();e.stopPropagation();if(e.currentTarget===e.target&&!noClose)onClose()}}
    onMouseDown={e=>{if(noClose||e.target!==ref.current)return;const r=ref.current!.getBoundingClientRect()
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)onClose()}}>
    <div className="sheet-inner">
      <header className="sheet-head"><div>{subtitle&&<div className="sheet-eyebrow">{subtitle}</div>}<h2>{title}</h2></div><IconBtn icon={X} title="关闭" disabled={noClose} onClick={onClose}/></header>
      <div className="sheet-body">{children}</div>
      {footer&&<footer className="sheet-footer">{footer}</footer>}
    </div>
  </dialog>
}
export function Empty({title="还没有记录",hint,action,icon:I=Inbox}:{title?:string,hint?:React.ReactNode,action?:React.ReactNode,icon?:LucideIcon}){
  return <div className="empty"><span className="empty-glyph"><I size={25}/></span><strong>{title}</strong>{hint&&<p>{hint}</p>}{action}</div>
}
export function Feedback({state,empty=false,children}:{state:{loading:boolean,error:string,data?:any,refresh:()=>void},empty?:boolean,children?:React.ReactNode}){
  if(state.error)return <Empty title="暂时无法显示" hint={state.error} icon={AlertCircle} action={<Btn onClick={state.refresh}>重新加载</Btn>}/>
  if(state.loading&&!state.data)return <div role="status" className="loading"><LoaderCircle size={19} className="spin"/>正在加载</div>
  return empty?<>{children||<Empty/>}</>:null
}
export function Status({children,tone=""}:{children:React.ReactNode,tone?:string}){
  return <span className={cls('status',tone)}>{children}</span>
}
export function SearchBox({value,onChange,placeholder="搜索",onEnter,autoFocus=false,extra}:{value:string,onChange:(v:string)=>void,placeholder?:string,onEnter?:()=>void,autoFocus?:boolean,extra?:React.ReactNode}){
  return <div className="searchbox"><Search size={17}/><input type="search" value={value} onChange={e=>onChange(e.target.value)} aria-label={placeholder} autoFocus={autoFocus} placeholder={placeholder} onKeyDown={e=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing)onEnter?.()}}/>{extra}</div>
}
export function Tabs({active,items,choose,compact=false}:{active:string,items:(string|[string,string,number?])[],choose:(v:string)=>void,compact?:boolean}){
  return <div className={cls("tabs",compact&&"compact")}>{items.map(i=>{
    const [v,label,n]=typeof i=='string'?[i,i]:i
    return <button type="button" aria-pressed={v===active} key={v} className={cls(v===active&&"selected")} onClick={()=>choose(v)}>{label}{n!=null&&<span>{fmt(n)}</span>}</button>
  })}</div>
}
export function Heading({title,sub,children}:{title:string,sub?:React.ReactNode,children?:React.ReactNode}){
  return <div className="heading"><div><h1>{title}</h1>{sub&&<p>{sub}</p>}</div>{children&&<div className="actions">{children}</div>}</div>
}
export function Field({label,hint,children}:{label:string,hint?:React.ReactNode,children:React.ReactNode}){
  return <label className="field"><span>{label}</span>{children}{hint&&<small>{hint}</small>}</label>
}
export function Pager({offset,limit,total,onPage}:{offset:number,limit:number,total:number,onPage:(v:number)=>void}){
  if(total<=limit)return null
  return <div className="pager"><span>{offset+1} – {Math.min(offset+limit,total)} / {fmt(total)}</span>
    <Btn disabled={!offset} onClick={()=>onPage(Math.max(0,offset-limit))}>上一页</Btn>
    <Btn disabled={offset+limit>=total} onClick={()=>onPage(offset+limit)}>下一页</Btn></div>
}
// A dropped chunk request should not replace an editor or an open document.
function PlainBody({text}:{text:string}){
  return <>
    <small role="status">暂时无法排版，已显示原文。</small>
    <div style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{text}</div>
  </>
}
const MarkdownBody=React.lazy(()=>import('./MarkdownBody').catch(()=>({default:PlainBody})))
export function Markdown({text}:{text:string}){
  return <article className="md"><React.Suspense fallback={<div role="status">正在排版…</div>}>
    <MarkdownBody text={text}/>
  </React.Suspense></article>
}
export function External({href,children,className=""}:{href:string,children:React.ReactNode,className?:string}){
  if(!href?.startsWith("https://"))return null
  return <a href={href} className={cls("link",className)} rel="noopener noreferrer" target="_blank">{children}<ArrowUpRight size={14}/></a>
}
export function Mono({value,copy=false}:{value:any,copy?:boolean}){
  const text=typeof value==='string'?value:JSON.stringify(value,null,2)
  return <div className="mono">{copy&&<CopyBtn text={text}/>}<pre>{text}</pre></div>
}
export const jumpTo=(s:Site,args?:Obj)=>{location.href=linkTo(s,args)}
export const UDate=({d}:{d:number})=><time dateTime={String(d)}>{textDate(d)}</time>
