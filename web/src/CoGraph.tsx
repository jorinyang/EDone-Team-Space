import {useRef,useState} from "react"
import {BookOpen,Boxes,Focus,GitBranch,MessagesSquare,RotateCcw} from "lucide-react"
import {Btn,type Obj} from "./lib"
import {hostName,kinds,short,states,type Task} from "./co"
import {Evidence} from "./CoPlan"
import {MemoryEvidence} from "./CoMemory"

type Pair=[number,number]
const width=822,height=364,w=218,h=106
const layout:Pair[]=[[24,55],[24,206],[302,129],[580,55],[580,206]]
const clamp=(x:number,y:number):Pair=>[Math.max(6,Math.min(x,width-w-6)),Math.max(6,Math.min(y,height-h-6))]
function path([a,b]:Pair,[x,y]:Pair){
  if(Math.abs(x-a)<w&&Math.abs(y-b)>=h){
    const down=y>b,from=b+(down?h:0),to=y+(down?0:h),mid=(from+to)/2
    return `M ${a+w/2} ${from} C ${a+w/2} ${mid},${x+w/2} ${mid},${x+w/2} ${to}`
  }
  const right=x>=a
  const start=a+(right?w:0),end=x+(right?0:w),middle=(start+end)/2
  return `M ${start} ${b+h/2} C ${middle} ${b+h/2},${middle} ${y+h/2},${end} ${y+h/2}`
}
export default function CoGraph({task:t}:{task:Task}){
  const [pos,set]=useState(layout),[chosen,select]=useState(2)
  const moving=useRef<{i:number,x:number,y:number,base:Pair}|undefined>(undefined)
  const graph=useRef<HTMLDivElement>(null)
  const put=(i:number,x:number,y:number)=>set(vals=>vals.map((p,j)=>j===i?clamp(x,y):p))
  const docs=t.knowledge||[], items=t.selected||[]
  const nodes=[
    {icon:MessagesSquare,tag:"来源会话",title:"会话 v"+t.source?.version,caption:t.source?.scope==="team"?"团队已发布":"负责人授权选段"},
    {icon:BookOpen,tag:"补充依据",title:t.memory?"记忆 "+t.memory.parts.length+" 段 · 知识 "+docs.length+" 段":docs.length?docs.length+" 段知识":"任务约束",caption:(t.required_terms?.length||0)+" 条逐字核对要求"},
    {icon:Boxes,tag:"共同依据",title:"第 "+t.revision+" 版交接",caption:short(t.basis)},
    ...t.slots.map(s=>({icon:GitBranch,tag:t.validate_first&&s.slot==="demo"?"验证第一项":hostName(s.host),title:s.deliverable,caption:s.stopped?"本轮已停止":s.waiting_first&&t.state==="active"?"等待首份成果":states[s.detached?"revoked":s.expired?"expired":s.status]}))]
  if(!t.source||nodes.length!==5)return <div className="co-panel">当前授权无法读取协作关系。</div>
  const r=chosen>=3?t.slots[chosen-3]:undefined
  const selected=r?.receipt?items.filter(x=>r.receipt!.included.includes(x.seq)):items
  return <section className="co-panel co-form co-graph-wrap">
    <div className="co-row">
      <div><h3>从原件到交付</h3><small>选择节点查看依据。拖动或用方向键调整位置，仅在本页生效。</small></div>
      <div className="co-row"><Btn icon={Focus} onClick={()=>graph.current?.querySelectorAll("button")[chosen]?.focus()}>聚焦所选</Btn>
        <Btn icon={RotateCcw} onClick={()=>set(layout)}>重排</Btn></div>
    </div>
    <div className="co-board">
      <div className="co-graph" ref={graph}>
        <svg viewBox={`0 0 ${width} ${height}`} aria-hidden="true" preserveAspectRatio="none">
          <defs>
            <marker id="co-direction" markerWidth="8" markerHeight="8" refX="8" refY="4" orient="auto">
              <polygon points="0,1 8,4 0,7" fill="var(--co-edge)"/>
            </marker>
            <marker id="co-direction-on" markerWidth="8" markerHeight="8" refX="8" refY="4" orient="auto">
              <polygon points="0,1 8,4 0,7" fill="var(--blue)"/>
            </marker>
          </defs>
          {[[0,2],[1,2],[2,3],t.validate_first?[3,4]:[2,4]].map(([a,b])=><path key={a+"-"+b} d={path(pos[a],pos[b])}
            markerEnd={a===chosen||b===chosen?"url(#co-direction-on)":"url(#co-direction)"}
            className={a===chosen||b===chosen?"on":""}/>)}
        </svg>
        {nodes.map(({icon:Icon,tag,title,caption},i)=>{
          const [x,y]=pos[i]
          return <button key={i} className={i===2?"is-core":""} aria-pressed={i===chosen}
            style={{left:x/width*100+"%",top:y/height*100+"%",width:w/width*100+"%",height:h}}
            onPointerDown={e=>{
              if(e.button!==0)return
              select(i);moving.current={i,x:e.clientX,y:e.clientY,base:pos[i]}
              e.currentTarget.setPointerCapture(e.pointerId)
            }} onPointerMove={e=>{
              const drag=moving.current
              if(!drag||drag.i!==i||!graph.current)return
              put(i,drag.base[0]+(e.clientX-drag.x)*width/graph.current.clientWidth,drag.base[1]+e.clientY-drag.y)
            }} onLostPointerCapture={()=>{moving.current=undefined}}
            onClick={()=>select(i)} onKeyDown={e=>{
              const dir:Record<string,Pair>={ArrowLeft:[-12,0],ArrowRight:[12,0],ArrowDown:[0,12],ArrowUp:[0,-12]}
              if(!dir[e.key])return
              e.preventDefault();select(i);const [dx,dy]=dir[e.key];put(i,x+dx,y+dy)
            }}>
            <span><Icon size={15}/>{tag}</span><b title={title}>{title}</b><small>{caption}</small>
          </button>
        })}
      </div>
    </div>
    <div className="co-row"><h3>{nodes[chosen].title}</h3><small>{r?"交接 "+short(r.receipt?.projection):"原件 "+short(t.source.sha)}</small></div>
    {r&&<p>{r.receipt?`已收到 ${r.receipt.included.length} 条会话记录，省略 ${r.receipt.omitted.length} 条可选记录。`:
      "尚无本人可见的领取回执。"}{r.issue}</p>}
    {t.validate_first&&<p className="co-notice">第一项交付 → 第二项对照成果编号和摘要验证 → 独立复核 → 负责人验收。撤回首份成果将停止关联验证。</p>}
    {(chosen===1||chosen===2)&&<MemoryEvidence index={t.memory}/>}
    {chosen===1&&<pre>{t.required_terms?.join("\n")||"没有额外的逐字匹配要求。"}</pre>}
    {(chosen===0||chosen===2)&&t.evidence?.corrections?.map((c:Obj)=><p key={c.by} className="co-notice">E{c.by} {kinds.correction} · 取代 E{c.previous}　{c.resolution}</p>)}
    {t.selected&&(!r||r.receipt)?<Evidence items={chosen===1?[]:selected} docs={chosen===0?[]:docs}/>:
    <small>具体材料由执行者按领取范围取回，其他人的原文不会在此展示。</small>}
  </section>
}
