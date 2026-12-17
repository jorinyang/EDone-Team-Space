import React,{useEffect,useRef,useState} from "react"
import {ArrowRight,ArrowDownRight,BookOpenCheck,Bot,Boxes,ChartNoAxesCombined,Check,ChevronLeft,ChevronRight,ClipboardCheck,FileInput,FileSearch,FolderKanban,Layers3,Move,Network,Route,Settings2,Sparkles,UserRoundCheck} from "lucide-react"
import {IconBtn,Obj,cls,fmt} from "./lib"

const icons=[FileSearch,Network,Bot,UserRoundCheck,FileInput,Settings2,ChartNoAxesCombined,ClipboardCheck,FolderKanban,Layers3,Route,Check,BookOpenCheck,Boxes,Sparkles]
const pad=(n:number)=>String(n).padStart(2,'0')
const truncate=(s:string,n:number)=>!s?'':Array.from(s).length>n?Array.from(s).slice(0,n-1).join('')+'…':s
export function caseNo(row:Obj){
  return row.position?'NO. '+String(row.position).padStart(3,'0'):'V.'+pad(row.version||1)
}
export function Poster({row:r}:{row:Obj}){
  const seed=r.position||Array.from(String(r.id)).reduce((a,c)=>a+c.charCodeAt(0),0)
  const p=r.poster||{},steps:string[]=p.steps||[],layout=seed%6
  const a=truncate(r.title,34)
  const split=a.length>7?a.search(/(?:AI|Skill|Agent|与|的|、|和|生成|分析|自动|管理|工坊|方案|组织|流程|部署|设计|决策|内容|系统|岗位|巡检)/i):-1
  const cut=split>1&&split<a.length-1&&Math.abs(split-a.length/2)<=3?split:a.length>6?Math.ceil(a.length/2):0
  const cap=(r.industry||r.company||r.author||r.kind)
  const points=[
    ['业务背景',p.problem||r.summary],
    ['人工判断',p.human||r.role],
    ['证据与阶段',p.evidence||r.stage],
    ['引用范围',r.boundary]
  ].filter(([_,v])=>!!v)
  return <div className={'folio folio-v'+layout} aria-hidden="true">
    <div className="folio-page">
      <div className="folio-banner"><span><img src="/brand/mark.svg" alt=""/>EDone</span><span>{truncate(cap,14)}　/　{caseNo(r)}</span></div>
      <div className="folio-intro">
        <span className="folio-type">{truncate(r.kind,12)}</span>
        <strong className={cls(a.length>14&&"long",a.length>22&&"longer")}>{a.slice(0,cut)}<em>{a.slice(cut)}</em></strong>
        <p>{truncate(r.summary,104)}</p>
      </div>
      <div className="folio-flow">
        <div className="folio-flow-title"><b>{steps.length?'业务任务链':'案例摘要'}</b><span>{truncate(r.role||r.industry||r.kind,17)}</span></div>
        {steps.length>1?<div className="folio-nodes">
          {steps.slice(0,4).map((label,i)=>{
            const I=icons[(i+layout*4)%icons.length]
            return <div key={i}><I/><span>{truncate(label,12)}</span>{i<steps.length-1&&<ArrowRight className="fp-next"/>}</div>
          })}
        </div>:<div className="folio-quote"><Route/>{truncate(steps[0]||r.featured||p.problem||r.stage||r.summary,70)}</div>}
      </div>
      <div className="folio-points">{points.map(([k,v],i)=><div key={k}><strong><i>{pad(i+1)}</i>{k}</strong><p>{truncate(v,48)}</p></div>)}</div>
      <div className="folio-foot"><span>{truncate(r.company||r.author||cap,14)}</span><span>{truncate(r.stage||r.kind,18)}</span></div>
    </div>
  </div>
}

type Select=(row:Obj)=>void
// A continuous perimeter, with extra room on the short edges for the title.
// Animate transforms only. Wheel input outside the posters still scrolls the page.
export function Orbit({items,total,choose,all}:{items:Obj[],total:number,choose:Select,all:()=>void}){
  const box=useRef<HTMLDivElement>(null)
  const [size,S]=useState([1040,720])
  const motion=useRef({value:0,target:0,animation:0,handle:0,x:0,y:0,direction:1,start:0,moved:false})
  const width=size[0],height=size[1],small=width<610
  const cols=width<430?3:width<610?4:width<800?5:width<1270?6:7
  const paper=Math.min((width-12)/(cols+1)*.9,height*.176,small?118:188)
  const rows=height>6.3*paper+160?2:1
  const slots=2*(cols+rows)
  const n=items.length
  const extent=Math.max(1,Math.min(n,slots))
  const paint=useRef<()=>void>(()=>{})
  useEffect(()=>{
    const node=box.current!
    const obs=new ResizeObserver(([e])=>S([e.contentRect.width,e.contentRect.height]))
    obs.observe(node)
    return()=>obs.disconnect()
  },[])
  function locate(d:number){
    const X=small?paper*.24:paper*.65,Y=paper*.84+(small?24:30)
    const W=width-2*X,H=height-2*Y
    const v=(d%(cols+rows))
    const back=d>=cols+rows
    const hor=v<cols
    const u=hor?v/cols:(v-cols)/rows
    let x=hor?X+W*u:X+W+paper*.045*Math.sin(Math.PI*u)
    let y=hor?Y-paper*.10*Math.sin(Math.PI*u):Y+H*u
    if(back){x=width-x;y=height-y}
    return {x,y,hor}
  }
  paint.current=()=>{
    const m=motion.current
    const nodes=box.current?.querySelectorAll<HTMLButtonElement>('.orbit-item')
    if(!nodes||!n)return
    const shift=(m.value%n+n)%n
    nodes.forEach((el,i)=>{
      const pos=(i+shift)%n
      const d=(pos+.5)*slots/extent
      const visible=pos<extent
      el.hidden=!visible
      if(!visible)return
      const {x,y,hor}=locate(d%slots)
      const angle=[-3,2,-1,3.3,-2,1,4,-4,1.4][i%9]
      el.style.transform='translate3d('+x.toFixed(2)+'px,'+y.toFixed(2)+'px,0) translate(-50%,-50%) rotate('+angle+'deg)'
      el.style.setProperty('--up',hor?(y<height*.5?'13%':'-13%'):'0%')
      el.style.setProperty('--side',!hor?(x<width*.5?'17%':'-17%'):'0%')
      el.style.setProperty('--tilt',(-angle)+'deg')
    })
  }
  function tick(){
    const m=motion.current,dist=m.target-m.value
    if(Math.abs(dist)<.004||window.matchMedia('(prefers-reduced-motion: reduce)').matches){
      m.value=m.target;m.animation=0
    }else{m.value+=dist*.21;m.animation=requestAnimationFrame(tick)}
    paint.current()
  }
  function step(delta:number){
    const m=motion.current
    m.target+=delta
    if(!m.animation)m.animation=requestAnimationFrame(tick)
  }
  useEffect(()=>{
    paint.current()
    const el=box.current!,m=motion.current
    function wheel(e:WheelEvent){
      if(e.ctrlKey||e.metaKey||!n)return
      const horizontal=Math.abs(e.deltaX)>Math.abs(e.deltaY)
      if(!horizontal&&!(e.target as Element).closest('.orbit-item')&&!e.shiftKey)return
      e.preventDefault()
      step(-Math.max(-2,Math.min(2,(horizontal?e.deltaX:e.deltaY)/(e.deltaMode?3:150))))
      window.clearTimeout(m.handle);m.handle=window.setTimeout(()=>step(Math.round(m.target)-m.target),190)
    }
    el.addEventListener('wheel',wheel,{passive:false})
    return()=>{el.removeEventListener('wheel',wheel);cancelAnimationFrame(m.animation);m.animation=0;clearTimeout(m.handle)}
  },[items,width,height])
  function start(e:React.PointerEvent){
    if(e.button!==0||!e.isPrimary||(e.target as Element).closest('.orbit-center'))return
    const m=motion.current,rect=box.current!.getBoundingClientRect()
    clearTimeout(m.handle)
    Object.assign(m,{start:m.target,x:e.clientX,y:e.clientY,direction:e.clientY-rect.top>height/2?-1:1,moved:false})
    drag.current=e.pointerId
  }
  const drag=useRef(-1)
  function slide(e:React.PointerEvent){
    if(drag.current!==e.pointerId)return
    const m=motion.current,dx=e.clientX-m.x,dy=e.clientY-m.y
    if(Math.hypot(dx,dy)<7&&!m.moved)return
    if(!m.moved){box.current!.setPointerCapture(e.pointerId);box.current!.classList.add("is-turning")}
    m.moved=true
    const off=Math.abs(dx)>=Math.abs(dy)?dx*m.direction:dy*(m.x-box.current!.getBoundingClientRect().left>width/2?1:-1)
    step(m.start+off/paper-m.target)
  }
  function finish(e:React.PointerEvent){
    if(drag.current!==e.pointerId)return
    const m=motion.current
    drag.current=-1
    box.current!.classList.remove("is-turning")
    if(m.moved)step(Math.round(m.target)-m.target)
  }
  return <div className="orbit" ref={box} style={{'--paper-w':paper+'px'} as React.CSSProperties} onPointerDown={start}
    onPointerMove={slide} onPointerUp={finish} onPointerCancel={finish} onKeyDown={e=>{
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();step(e.key==='ArrowRight'?-1:1)}
    }}>
    <div className="orbit-center">
      <div className="orbit-logo"><img alt="" src="/brand/mark.svg"/><b>EDone</b> Team Space</div>
      <h1><span>AI</span> 实践<br/>案例展</h1>
      <button className="to-grid" onClick={all}>全部案例 <span>{fmt(total)}</span><ArrowDownRight size={18}/></button>
      <div className="orbit-nav"><IconBtn title="上一组海报" icon={ChevronLeft} onClick={()=>step(1)}/><span><Move size={14}/>拖动海报，点开阅读</span><IconBtn title="下一组海报" icon={ChevronRight} onClick={()=>step(-1)}/></div>
    </div>
    {items.map((row,i)=><button type="button" key={row.id} className="orbit-item" aria-label={'查看案例 '+row.title}
      onClick={e=>{if(!motion.current.moved||e.detail===0)choose(row)}}
      onDragStart={e=>e.preventDefault()}>
      <div className="orbit-paper"><Poster row={row}/><strong>{row.title}</strong><small>{caseNo(row)}</small></div>
    </button>)}
  </div>
}
