import React,{useEffect,useRef,useState} from "react"
import {ArrowUp,ArrowUpRight,BookOpen,ChevronDown,GalleryHorizontalEnd,Globe2,Image,Layers3,LockKeyhole,RefreshCcw,Search,SlidersHorizontal,Sparkles} from "lucide-react"
import {Btn,call,can,changeParams,cls,Empty,Feedback,fmt,linkTo,Obj,Pager,param,SearchBox,Status,Tabs,useApp,useDebounce,useTool} from "./lib"
import {Orbit,Poster,caseNo} from "./Poster"
import CaseReader from "./CaseReader"
import {AllExhibits} from "./Exhibit"
import "./gallery.css"

function Hall(){
  const {me}=useApp()
  const [text,S]=useState(param("q")),q=useDebounce(text.trim())
  const [mode,M]=useState(param("mine")?'mine':param("featured")?'featured':'all')
  const [kind,K]=useState(param("kind")),[industry,I]=useState(param("industry")),[role,R]=useState(param("role"))
  const [offset,O]=useState(0),[chosen,C]=useState({id:param('case'),draft:!!param('draft')})
  const [links,L]=useState(false)
  const top=useRef<HTMLDivElement>(null),table=useRef<HTMLDivElement>(null)
  const limit=24,mine=mode==='mine'
  const intro=useTool("case.list",{limit:100},can(me,'case.list'))
  const plain=!(q||kind||industry||role||offset||mode!=='all')
  const state=useTool("case.list",{q,kind,industry,role,featured:mode==='featured',mine,limit,offset},!plain&&can(me,'case.list'))
  const list=plain?intro:state
  const data=list.data,facets=data?.facets||{}
  const examples:Obj[]=intro.data?.items||[]
  const items:Obj[]=(data?.items||[]).slice(0,limit)
  const mayRead=can(me,'case.read')
  const [jump,J]=useState(!!(text||kind||industry||role||param('browse')||mode!=='all'))
  function scroll(){
    table.current?.scrollIntoView({block:'start'})
  }
  useEffect(()=>{
    if(jump&&!chosen.id&&!intro.loading&&!list.loading){
      requestAnimationFrame(scroll);J(false)
    }
  },[chosen.id,jump,intro.loading,list.loading])
  useEffect(()=>{changeParams({q,kind,role,industry,featured:mode==='featured'?'1':'',mine:mine?'1':''})},[q,kind,industry,role,mode])
  function reset(m:string){
    K('');I('');R('');O(0);S('');M(m)
  }
  function select(r?:Obj,edit=false){
    const id=r?.id||'',draft=!!id&&edit
    C({id,draft});changeParams({case:id,draft:draft?'1':'',edit:''})
  }
  function close(){select();if(mine)J(true)}
  function dropdown(k:string,label:string,value:string,set:(v:string)=>void){
    return <select aria-label={label} value={value} onChange={e=>{set(e.target.value);O(0)}}>
      <option value="">{label}</option>
      {(facets[k]||[]).map((x:Obj)=><option value={x.name} key={x.name}>{x.name} · {x.count}</option>)}
    </select>
  }
  if(!can(me,'case.list')&&!chosen.id)return <Empty icon={LockKeyhole} title="暂无案例目录权限" hint="请联系管理员开通 case.list。"/>
  return <div className="gallery" ref={top}>
    {mayRead&&examples.length>0&&<Orbit items={examples} total={intro.data?.total} choose={select} all={()=>{reset('all');scroll()}}/>}
    <div className="g-collection" ref={table}>
      <div className="heading">
        <div><h2>案例画廊</h2><p>按业务任务查找案例，引用前核对来源。</p></div>
        <div className="actions">
          {can(me,"case.exhibits")&&<Btn icon={Globe2} onClick={()=>L(true)}>对外展页</Btn>}
          {can(me,"case.convert")&&<a className="btn primary" href={linkTo("kb")}><BookOpen size={16}/>从知识库转案例</a>}
        </div>
      </div>
      <div className="g-filter">
        <Tabs active={mode} choose={reset} items={[['all','全部',intro.data?.all],['featured','精选',intro.data?.selected],['mine','我的案例']]}/>
        <SearchBox value={text} onChange={v=>{S(v);O(0)}} placeholder="搜索案例、企业、职能或作者"/>
      </div>
      <div className="g-facets">
        <button className={cls(!kind&&"active")} aria-pressed={!kind} onClick={()=>{K('');O(0)}}>全部类型</button>
        {facets.kind?.map((x:Obj)=><button key={x.name} className={cls(x.name===kind&&'active')} aria-pressed={x.name===kind} onClick={()=>{K(kind===x.name?'':x.name);O(0)}}>{x.name}</button>)}
      </div>
      <div className="g-meta">
        <div className="row"><strong aria-live="polite">{list.loading?'查找中':'找到 '+fmt(data?.total)+' 件案例'}</strong>
          {mine?<small>草稿仅自己可见</small>:<small className="row"><LockKeyhole size={13}/>团队内部</small>}</div>
        <div className="actions">{dropdown('industry','全部行业',industry,I)}{dropdown('role','全部职能',role,R)}
          {!!(q||kind||industry||role)&&<Btn icon={RefreshCcw} tone="quiet" onClick={()=>reset(mode)}>清除筛选</Btn>}</div>
      </div>
      <Feedback state={list} empty={!items.length}>
        <Empty icon={mine?GalleryHorizontalEnd:Search} title={mine?'还没有符合条件的个人案例':'没有找到案例'} hint={mine?'在知识库的资料详情或听记中点「一键转案例」，就可以在这里继续编辑。':'尝试其他关键词或清除筛选条件。'} action={<Btn onClick={()=>reset("all")}>回到全部案例</Btn>}/>
      </Feedback>
      {items.length>0&&<div className="case-grid" aria-busy={list.loading}>{items.map(r=>
        <button key={r.id} className="case-tile" aria-label={r.title} disabled={!mayRead} onClick={()=>select(r,mine)}>
          <div className="case-print"><Poster row={r}/></div>
          <div className="case-caption"><div className="spread"><span>{r.kind}</span>
            {mine?<Status tone={r.version===r.team_version?'green':'violet'}>{!r.team_version?'个人草稿':r.version===r.team_version?'已发布':'草稿更新'}</Status>:<small>{caseNo(r)}</small>}</div>
            <div className="case-card-title"><strong>{r.title}</strong><ArrowUpRight size={20}/></div>
            <small>{[r.company||r.author,r.industry].filter(Boolean).join('　/　')||r.stage}</small>
          </div>
        </button>)}</div>}
      <Pager limit={limit} offset={offset} total={data?.total||0} onPage={v=>{O(v);scroll()}}/>
      {!!examples.length&&<div className="g-return"><Btn icon={ArrowUp} onClick={()=>window.scrollTo({top:0})}>回到展厅</Btn></div>}
    </div>
    {chosen.id&&<CaseReader key={chosen.id} id={chosen.id} draft={chosen.draft} close={close} changed={()=>{intro.refresh();state.refresh()}}/>}
    {links&&<AllExhibits close={()=>L(false)}/>}
  </div>
}
export default function Gallery(){
  const deep=location.pathname.match(/^\/case\/([\w-]{1,100})\/?$/)
  if(deep)return <CaseReader standalone id={deep[1]} draft={!!param("draft")} changed={()=>{}} close={()=>location.assign('/?browse=1')}/>
  return <Hall/>
}
