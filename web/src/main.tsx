import ComputeAssist from "./ComputeAssist"
import React,{Suspense,lazy,useState,useEffect,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {ArrowRight,ArrowUpRight,BookOpen,CalendarDays,Check,ChevronDown,ChevronRight,CircleHelp,Command,Copy,ExternalLink,FileText,KeyRound,Keyboard,LoaderCircle,LogOut,Menu,MessageSquare,Mic,Search,Settings,ShieldCheck,SlidersHorizontal,Sparkles,Workflow,X,Boxes,Layers3,Network,TriangleAlert,SquareArrowOutUpRight} from 'lucide-react'
import {api,Btn,can,call,showCompute,cls,domains,Empty,Feedback,formVals,IconBtn,linkTo,Me,Obj,param,roleName,setMe,Sheet,shortName,Site,site,Status,Toast,useApp,useDebounce,useLoad,Workspace,errText,changeParams} from './lib'
import {Brand,Login} from './Visuals'
import Receiver from './Receiver'
import './base.css'
import './home.css'

const Consent=lazy(()=>import('./Consent'))
type Route=React.ComponentType|null|undefined
const navGroups: [string,Site[]][]=[
  ["",["work"]],["业务协作",["project","courses"]],["团队资产",["kb","case","context","ability"]],["管理",["mcp","compute"]]
]
const isLoop=site==="mcp"&&param("tab")==="loops"
const isFileMemory=site==="work"&&param("tab")==="memory"
const isCollaboration=site==='work'&&param('tab')==='collab'
// Route code is static. Start only the requested module in parallel with the
// session check. No page mounts or data calls happen before authorization.
function loadRoute(){
  if(isFileMemory)return import('./FileMemory')
  if(isCollaboration)return import('./Collaboration')
  if(isLoop)return import('./Loops')
  switch(site){
    case 'work':return import('./Home')
    case 'compute':return import('./Compute')
    case 'context':return import('./Map')
    case 'case':return import('./Gallery')
    case 'kb':return import('./Library')
    case 'project':return import('./Projects')
    case 'ability':return import('./Ability')
    case 'mcp':if(location.pathname!=='/oauth/consent')return import('./Admin')
  }
}
function MainPage({Page}:{Page:Route}){
  const {me}=useApp()
  if(isCollaboration&&!can(me,"collab.list"))return <Empty title="没有协作权限" hint="请核对账号的协作权限。"/>
  if(site==='courses')return <a href="/home" className="btn primary">进入课程运营</a>
  if(site==='compute'&&!showCompute(me))return <Empty title="没有算力中心访问权限" hint="请联系团队管理员检查成员权限。"/>
  if(Page===null)throw new Error('页面资源加载失败')
  if(Page&&(isFileMemory||isCollaboration))return <Receiver key={me.id}><Page/></Receiver>
  return Page?<Page/>:<div className="loading"><LoaderCircle size={20} className="spin"/>正在打开</div>
}
function QuickSearch({initial,close}:{initial:string,close:()=>void}){
  const {me}=useApp()
  const [q,set]=useState(initial)
  const key=useDebounce(q.trim(),220)
  const sources:[string,Site,string,string,any][]=[
    ['kb.search','kb','知识库','doc', {limit:6}],
    ['session.list','context','会话','session',{limit:4}],
    ['case.list','case','案例','case',{limit:4}],
    ['project.list','project','项目','project',{limit:4}],
    ['skill.list','ability','Skill','skill',{limit:4}],
    ['connector.list','ability','MCP 服务','connector',{limit:4}],
    ['oss.list','ability','开源项目','oss',{limit:4}]
  ]
  const results=useLoad(async()=>{
    const ok:Obj[]=[];const fail:string[]=[]
    for(const result of await Promise.all(sources.filter(([name])=>can(me,name)).map(async ([name,to,label,field,params])=>{
      try{const data=await call(name,{...params,q:key})
        return {to,label,field,items:data.items as Obj[],err:false}
      }catch{return {to,label,field,items:[],err:true}}
    }))){
      if(result.err)fail.push(result.label)
      else if(result.items.length)ok.push(result)
    }
    return {ok,fail}
  },[key],!!key)
  const box=useRef<HTMLDivElement>(null)
  const all=(Object.keys(domains) as Site[]).filter(name=>name!==site&&(name!=='compute'||showCompute(me)))
  function keydown(e:React.KeyboardEvent){
    if(e.nativeEvent.isComposing)return
    const links=Array.from(box.current?.querySelectorAll<HTMLAnchorElement>("a")||[])
    const cur=links.indexOf(document.activeElement as HTMLAnchorElement)
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();links[(cur+(e.key==='ArrowDown'?1:-1)+links.length)%links.length]?.focus()}
    if(e.key==='Enter'&&cur<0&&q.trim()){e.preventDefault();location.href=linkTo('kb',{q:q.trim()})}
  }
  return <Sheet title="搜索与跳转" onClose={close} wide modal>
    <div className="command" ref={box} onKeyDown={keydown}>
      <div className="searchbox"><Search size={19}/><input autoFocus type="search" maxLength={180} placeholder="搜索知识、案例、会话、项目或能力" value={q} onChange={e=>set(e.target.value)}/>{results.loading&&<LoaderCircle size={16} className="spin"/>}</div>
      {!key?<><h4>快速前往</h4>{all.map(name=>{const I=domains[name].icon;return <a className="cmditem" key={name} href={linkTo(name)}><I size={18}/>{domains[name].name}<ChevronRight size={15}/></a>})}</>:
      <>
        {!!results.data?.fail.length&&<p className="warn">部分范围暂不可用 · {results.data?.fail.join('、')}</p>}
        {!results.loading&&!results.data?.ok.length&&<Empty icon={Search} title="没找到相关结果" hint="换一个项目名、关键词或人名试试。"/>}
        {results.data?.ok.map((group:Obj)=>{
          const to=group.to as Site,I=domains[to].icon
          return <div key={group.field}><h4>{group.label}</h4>{group.items.map((r:Obj)=>{
            const field=to==='kb'&&r.category==='听记'?'minute':group.field
            return <a className="cmditem" key={r.id} href={linkTo(to,{[field]:r.id,...(field==="connector"?{tab:"mcp"}:field==="oss"?{tab:"oss"}:{}),...(field==="doc"&&r.part?{part:r.part,offset:r.offset}: {})})}>
              <I size={17}/><span className="grow truncate">{r.company?r.company+' · ':''}{r.title||r.name}</span><small className="desktop">{r.category||r.author||''}</small><ArrowUpRight size={15}/></a>
          })}</div>
        })}
        <a className="link" href={linkTo("kb",{q:key})}>在知识库深入查找「{key.slice(0,20)}」<ArrowRight size={14}/></a>
      </>}
    </div>
  </Sheet>
}
function flowPage(){
  if(site==='compute')return '/compute/flows#compute'
  if(isFileMemory||isCollaboration)return '/compute/flows#'+(isFileMemory?'memory':'collab')
  const first:Partial<Record<Site,string>>={work:'meeting',kb:'evidence',case:'publish',ability:'skill',project:'project',context:'version',mcp:'oauth',courses:'class'}
  return "https://work.team.example.test/guide/flows.html#"+(isLoop?'loop':site==='kb'&&param('tab')==='minutes'?'minutes':first[site]||'meeting')
}
function Support({close}:{close:()=>void}){
  const {me}=useApp()
  return <Sheet title="使用指南" onClose={close} subtitle="EDone Team Space">
    <div className="stack guide">
      {(me.guide||isFileMemory||isCollaboration)&&<section className="note stack">
        <strong>按任务查找操作步骤</strong>
        <p>点选图中步骤，查看操作说明和权限要求。</p>
        <div className="actions">
          {me.guide&&<a className="link" target="_blank" rel="noopener" href="https://work.team.example.test/guide/">打开视频手册 <ArrowUpRight size={15}/></a>}
          <a className="link" target="_blank" rel="noopener" href={flowPage()}>探索协作流程 <ArrowUpRight size={15}/></a>
        </div>
      </section>}
      {[
       ['先找到原文','在工作台输入项目、行业或任务名。知识库可按来源教师和类型筛选，点击结果查看原文位置。启用深入检索时，服务器会按相关性重新排列候选资料。','kb','打开知识库'],
       ['用听记接续工作','在知识库的听记专区选择纪要、转写或两者，确认团队可见。发布后可在公共会话看板加入画布。撤回后两处同时下架。','kb','前往听记专区'],
       ['把资料做成案例','在资料或听记详情点「一键转案例」，先生成个人草稿，复核后加入团队画廊。对外展示需负责人另外撰写脱敏稿并确认使用授权。','case','打开案例画廊'],
       ['给另一个会话补充背景','在画布右侧添加会话或背景卡。从来源卡右侧圆点拖到目标会话左侧，复核后建立引用。Agent 通过 MCP 同步，回执代表已取回。剥离会阻止新读取，无法删除已经进入模型历史的内容。','context','打开上下文地图'],
       ['把能力交给 Agent','在能力中心核对文件清单、发布人和脚本标记。令牌只授予需要的工具。不要在聊天窗口、公开交接或 Skill 中写入密钥。','ability','查看能力'],
       ['连接个人 Agent','在 MCP 管理中选择客户端并复制配置。优先使用 OAuth 登录，核对回调地址后只勾选所需工具。也可以创建独立的个人令牌。','mcp','连接与授权']
      ].map(([title,body,dest,link],i)=><section key={title}><h3>{i+1}. {title}</h3><p>{body}</p><a className="link" href={linkTo(dest as Site,i===1?{tab:"minutes"}:{})}>{link}<ArrowRight size={14}/></a></section>)}
    </div>
  </Sheet>
}
function Account({close,logout}:{close:()=>void,logout:()=>void}){
  const {me,toast}=useApp()
  return <Sheet title="我的账号" onClose={close} modal>
    <div className="stack">
      <div className="user"><div className="avatar">{shortName(me.name)[0]}</div><div><b>{me.name}</b><small>{roleName(me)} · EDone Team Space</small></div></div>
      <p className="note">此账号已通过钉钉企业成员校验。你有 {me.allowed.length} 项已授权的工具，个人资料和私有交接只对本人开放。</p>
      <a href={linkTo('mcp',{tab:'tokens'})} className="cmditem"><KeyRound size={17}/>连接与授权<ChevronRight size={16}/></a>
      <a href={linkTo('mcp',{tab:'audit'})} className="cmditem"><ShieldCheck size={17}/>查看调用记录<ChevronRight size={16}/></a>
      <Btn icon={LogOut} onClick={async()=>{try{await api('/logout',{});logout()}catch(e){toast(errText(e),'err')}}}>退出所有中心</Btn>
    </div>
  </Sheet>
}
function Sidebar({account,help,hide}:{account:()=>void,help:()=>void,hide:()=>void}){
  const {me}=useApp()
  return <aside className="rail" aria-label="中心导航">
    <div className="rail-logo"><a href={linkTo('work')}><Brand/></a><IconBtn icon={X} title="收起导航" className="mobile" onClick={hide}/></div>
    <div className="rail-scroll">
      {navGroups.map(([heading,items])=><nav key={heading||'main'} aria-label={heading||"主页"}>
        {heading&&<div className="rail-caption">{heading}</div>}
        {heading==="业务协作"&&can(me,"collab.list")&&<a href={linkTo("work",{tab:"collab"})} onClick={hide}
          aria-current={isCollaboration?"page":undefined} className={cls("rail-link",isCollaboration&&"active")}>
          <Network size={18}/>智能体协作</a>}
        {heading==="业务协作"&&can(me,"memory.books")&&<a href={linkTo("work",{tab:"memory"})} onClick={hide}
          aria-current={isFileMemory?"page":undefined} className={cls("rail-link",isFileMemory&&"active")}>
          <BookOpen size={18}/>文件记忆</a>}
        {items.filter(name=>name!=='compute'||showCompute(me)).map(name=>{const I=domains[name].icon,sel=name===site&&!isLoop&&!isCollaboration&&!isFileMemory
          return <a key={name} href={linkTo(name)} aria-current={sel?'page':undefined} className={cls('rail-link',sel&&'active')}><I size={18}/>{domains[name].short}{name==='courses'&&<ArrowUpRight className="trailing" size={14}/>}</a>})}
      </nav>)}
      {can(me,'spec.list')&&<a className={cls('rail-link',isLoop&&'active')} href={linkTo('mcp',{tab:'loops'})}><Workflow size={18}/>标准与工作流</a>}
      {(me.guide||site==='compute'||isFileMemory||isCollaboration)&&<a className="rail-link" href={flowPage()} target="_blank" rel="noopener"><Network size={18}/>协作流程图<ArrowUpRight className="trailing" size={14}/></a>}
    </div>
    <div className="rail-footer">
      <button className="rail-link" onClick={help}><CircleHelp size={18}/>使用指南</button>
      <hr/>
      <button className="user" onClick={account}><div className="avatar">{shortName(me.name)[0]}</div><div className="copy"><b>{shortName(me.name)}</b><small>{roleName(me)}</small></div><ChevronDown size={16} className="muted"/></button>
    </div>
  </aside>
}
function ToastPop({message,kind}:{message:string,kind:string}){
  const ref=useRef<HTMLDivElement>(null)
  useEffect(()=>{const el=ref.current;if(!el)return
    if(el.showPopover)el.showPopover()
    return()=>{if(el.hidePopover&&el.isConnected)el.hidePopover()}
  },[message])
  return <div ref={ref} popover="manual" role="status" className={cls("toasts",kind)}>{message}</div>
}
function Authenticated({me,logout,page}:{me:Me,logout:()=>void,page:Route}){
  const [drawer,menu]=useState(false)
  const [help,H]=useState(false);const [account,A]=useState(!!param('account'))
  const [query,Q]=useState<string|null>(null)
  const [notice,set]=useState<{message:string,kind:string}>()
  const timer=useRef(0)
  const toast:Toast=(message,kind="ok")=>{set({message,kind});window.clearTimeout(timer.current);timer.current=window.setTimeout(()=>set(undefined),4400)}
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(e.key==="Escape")menu(false)
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&!document.querySelector("dialog[open]")){
        e.preventDefault();Q('')
      }
    }
    window.addEventListener('keydown',key)
    return()=>window.removeEventListener("keydown",key)
  },[])
  return <Workspace.Provider value={{me,toast,command:(q='')=>Q(q),help:()=>H(true)}}>
    <div className={cls("app",drawer&&"drawer-open")}>
      {drawer&&<button className="drawer-back mobile" aria-label="关闭菜单" onClick={()=>menu(false)}/>}
      <Sidebar help={()=>{H(true);menu(false)}} account={()=>{A(true);menu(false)}} hide={()=>menu(false)}/>
      <div className="app-body">
        <header className="topbar">
          <div className="crumb">
            <IconBtn title="展开导航" icon={Menu} className="mobile" onClick={()=>menu(true)}/>
            <a href={linkTo("work")} className="desktop">EDone团队</a><ChevronRight size={14} className="desktop"/><b>{isFileMemory?'文件记忆':isCollaboration?'智能体协作':isLoop?'标准与工作流':domains[site].short}</b>
          </div>
          <div className="tools">
            <button aria-label="搜索与跳转" onClick={()=>Q('')} className={site==="work"?"icon-btn mobile":"top-search"}><Search size={17}/>{site!=='work'&&<><span className="desktop">全局搜索</span><kbd className="desktop">Ctrl K</kbd></>}</button>
            {site==='work'&&<span className="muted desktop today"><CalendarDays size={15}/>{new Date().toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'long',day:'numeric',weekday:'long'})}</span>}
            <ComputeAssist feature="assist" label="算力助手" compact text=""/>
            <IconBtn title="使用指南" icon={CircleHelp} onClick={()=>H(true)}/>
            <button aria-label="我的账号" onClick={()=>A(true)} className="avatar mobile">{shortName(me.name)[0]}</button>
          </div>
        </header>
        <main className={site==='context'?'frame':'page'}>
          <Suspense fallback={<div className="loading"><LoaderCircle size={20} className="spin"/>正在打开</div>}><MainPage Page={page}/></Suspense>
        </main>
      </div>
    </div>
    {query!==null&&<QuickSearch initial={query} close={()=>Q(null)}/>}
    {account&&<Account close={()=>{A(false);changeParams({account:''})}} logout={logout}/>}
    {help&&<Support close={()=>H(false)}/>}
    {notice&&<ToastPop {...notice}/>}
  </Workspace.Provider>
}
function App(){
  const [page,setPage]=useState<Route>()
  useEffect(()=>{
    loadRoute()?.then(module=>setPage(()=>module.default),()=>setPage(null))
  },[])
  const [me,setUser]=useState<Me|null|undefined>()
  const [err,setErr]=useState("")
  const logout=()=>{setMe(null);setUser(null)}
  useEffect(()=>{
    api<Me>('/me').then(x=>{setMe(x);setUser(x)}).catch(e=>{logout();if(errText(e)!=='请重新登录')setErr(errText(e))})
    window.addEventListener('edone-logout',logout)
    return()=>window.removeEventListener('edone-logout',logout)
  },[])
  if(me&&site==="mcp"&&location.pathname==="/oauth/consent")return <Suspense fallback={<div className="loading"><Brand/></div>}><Consent me={me}/></Suspense>
  return me===undefined?<div className="loading" style={{height:'90vh'}}><Brand/></div>:me?<Authenticated me={me} logout={logout} page={page}/>:<Login error={err}/>
}
class Boundary extends React.Component<{children:React.ReactNode},{error:boolean}>{
  state={error:false}
  static getDerivedStateFromError(){return {error:true}}
  render(){return this.state.error?<main className="page"><Brand/><Empty title="页面未能正常加载" hint="页面可能已更新，请刷新后重试。" action={<Btn icon={ArrowRight} tone="primary" onClick={()=>location.reload()}>重新加载</Btn>}/></main>:this.props.children}
}
createRoot(document.getElementById("root")!).render(<Boundary><App/></Boundary>)
