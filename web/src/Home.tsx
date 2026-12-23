import {useState} from 'react'
import {ArrowUpRight,ArrowRight,ChevronRight,CalendarDays,Network,ArrowDown,Search,Box,Mic,Library,FileText,MessageSquare,UsersRound,Layers,Plus,ClipboardCheck,Clock3,CalendarCheck2,CalendarX2,KeyRound,CalendarPlus,ShieldCheck} from "lucide-react"
import {showCompute,linkTo,site,textDate,day,can,cls,domains,Btn,Status,fmt,useApp,useTool,shortName,Site,Feedback,Empty,Obj,chinaNow} from './lib'
import {Glyph} from './Visuals'
import {ProjectBadge} from './ProjectBadge'
function PanelHeader({title,to,args,link="查看全部"}:{title:string,to:Site,args?:Obj,link?:string}){
  return <header className="panel-head"><h2>{title}</h2><a className="link" href={linkTo(to,args)}>{link}<ArrowRight size={14}/></a></header>
}
function DatePanel(){
  const {me}=useApp(),today=chinaNow()
  const start=textDate(Date.now())
  const rangeEnd=new Date()
  rangeEnd.setDate(rangeEnd.getDate()+31)
  const data=useTool('project.calendar',{start,end:textDate(+rangeEnd),limit:5},can(me,"project.calendar"))
  const monday=new Date(today)
  monday.setDate(today.getDate()-((today.getDay()+6)%7));monday.setHours(0,0,0,0)
  const dates=Array.from({length:7},(_,i)=>{const d=new Date(monday);d.setDate(d.getDate()+i);return d})
  return <section className="panel calendar-card">
    <PanelHeader title="公共日程" to="project" args={{tab:"calendar"}} link="日历"/>
    <div className="calendar-week">
      {dates.map((d,i)=><a href={linkTo("project",{tab:"calendar",date:d.toLocaleDateString("sv-SE")})} className={cls("date-col",today.toDateString()==d.toDateString()&&'current')} key={i}>
        <small>{'一二三四五六日'[i]}</small><strong>{d.getDate()}</strong></a>)}
    </div>
    <Feedback state={data}/>
    {data.data?.items.map((r:Obj)=><a key={r.id} className="home-date" href={linkTo('project',{project:r.project})}><Clock3 size={16}/><div><strong>{r.title}</strong><small>{day(r.start)}</small></div></a>)}
    {data.data&&!data.data.items.length&&<div className="calendar-blank"><CalendarCheck2 size={18}/><div><strong>未来一个月暂无安排</strong><a className="link" href={linkTo('project',{tab:'calendar'})}>查看历史日程</a></div></div>}
  </section>
}
export default function Home(){
  const {me,command}=useApp()
  const now=chinaNow(),hour=now.getHours()
  const [q,set]=useState('')
  const stats=useTool('kb.stats',{},can(me,'kb.stats'))
  const projects=useTool("project.list",{limit:4},can(me,'project.list'))
  const board=useTool("session.list",{scope:'team',limit:3},can(me,'session.list'))
  const skills=useTool("skill.list",{limit:1},can(me,'skill.list'))
  const cases=useTool("case.list",{limit:3,featured:true},can(me,'case.list'))
  const shortcuts=[
    {name:'kb',title:"查找资料",text:stats.data?fmt(stats.data.total)+" 份资料与听记":"查找原文和来源"},
    {name:'context',title:"接续会话",text:board.data?.total?board.data.total+" 条公开会话":"管理背景与交接"},
    {name:'ability',title:"获取能力",text:skills.data?fmt(skills.data.total)+" 份 Skill · MCP 服务及开源项目":"查找技能、MCP 和开源项目"}
  ] as const
  return <div className="home">
    <section className="home-top">
      <div className="spread"><h1>{hour<6?'夜深了':hour<12?'上午好':hour<14?'中午好':hour<18?'下午好':'晚上好'}，{shortName(me.name)}</h1>
        <a className="btn plain desktop" href={linkTo("kb",{tab:"minutes",publish:"1"})}><Mic size={16}/>发布听记</a></div>
      <form className="omnibox" role="search" onSubmit={e=>{e.preventDefault();command(q)}}>
        <Search size={21}/><input aria-label="搜索团队内容" placeholder="搜索团队资料、案例、项目和已公开的会话" value={q} maxLength={180} onChange={e=>set(e.target.value)}/>
        {!q&&<kbd className="desktop">Ctrl K</kbd>}
        <button aria-label="搜索" type="submit"><ArrowRight size={20}/></button>
      </form>
      <div className="home-shortcuts">{shortcuts.map((s,i)=>
        <a href={linkTo(s.name)} key={s.name} className={'shortcut shortcut-'+s.name}>
          <Glyph name={s.name}/><div><strong>{s.title}</strong><span>{s.text}</span></div><ArrowUpRight size={17}/>
        </a>)}
      </div>
    </section>
    <div className="home-columns">
      <div className="stack">
        <section className="panel">
          <PanelHeader title="近期项目" to="project"/>
          <div className="home-list">
            {projects.data?.items.map((p:Obj)=><a key={p.id} className="project-line" href={linkTo('project',{project:p.id})}>
              <div className={'project-icon '+p.status}><Layers size={18}/></div>
              <div className="grow"><strong className="truncate">{p.title}</strong>
              <small className="truncate">{p.owner||'项目记录'}　·　{p.as_of||textDate(p.updated)} 更新</small></div>
              <ProjectBadge status={p.status}/><ChevronRight size={16} className="muted desktop"/>
            </a>)}
            <Feedback state={projects} empty={!projects.data?.total}><Empty title={can(me,'project.list')?'还没有项目':'未开通项目查看权限'}/></Feedback>
          </div>
        </section>
        <section className="panel">
          <PanelHeader title="精选案例" to="case" args={{featured:1}}/>
          <div className="home-list">
            {cases.data?.items.map((c:Obj)=><a key={c.id} className="home-case" href={linkTo("case",{case:c.id})}>
              <div className="grow"><strong>{c.title}</strong><span className="truncate">{c.featured}</span></div>
              <small className="desktop">{c.company}</small><ArrowUpRight size={16}/></a>)}
            <Feedback state={cases} empty={!cases.data?.total}/>
          </div>
        </section>
      </div>
      <div className="stack">
        <DatePanel/>
        <section className="panel team-board">
          <PanelHeader title="公共会话看板" to="context" args={{board:"1"}} link="打开"/>
          {board.data?.items.map((b:Obj)=><a className="board-item" key={b.id} href={linkTo('context',{session:b.id})}>
            {b.kind==='minutes'?<Mic size={16}/>:<MessageSquare size={16}/>}<div><b>{b.title}</b><small>{b.author}　·　{b.agent}</small></div></a>)}
          <Feedback state={board} empty={!board.data?.total}><div className="board-blank">
            <div className="board-sketch"><div><MessageSquare size={17}/></div><span/><div><Mic size={17}/></div><span/><div><Network size={17}/></div></div>
            <b>还没有团队会话</b><p>选择一份交接稿或钉钉听记，确认后与团队共享。</p>
          </div></Feedback>
          <div className="board-cta"><a className="btn soft" href={linkTo('kb',{tab:'minutes',publish:'1'})}><Mic size={15}/>发布听记</a><a className="btn plain" href={linkTo('context',{new:"1"})}><Plus size={15}/>新建会话</a></div>
        </section>
        {showCompute(me)&&<a className="mcp-cta panel" href={linkTo('compute')}>
          <domains.compute.icon size={18}/><div className="grow"><strong>算力中心</strong><small>可用模型、人民币额度与个人密钥</small></div><ChevronRight size={16}/>
        </a>}
        <a className="mcp-cta panel" href={linkTo('mcp',{tab:'tokens'})}>
          <KeyRound size={18}/><div className="grow"><strong>连接我的 Agent</strong><small>钉钉 OAuth 登录或个人令牌</small></div><ChevronRight size={16}/>
        </a>
      </div>
    </div>
  </div>
}
