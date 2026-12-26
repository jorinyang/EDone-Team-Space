import {useState} from "react"
import {Archive,ArrowUpRight,Check,ChevronRight,ClipboardCheck,Download,FileCheck2,FileClock,FileText,GitBranch,History,MessagesSquare,Network,RefreshCw,ShieldCheck,Unlink} from "lucide-react"
import {Btn,bytes,can,errText,fmt,linkTo,type Obj,textDate,useApp,useLoad} from "./lib"
import {actions,co,download,getFile,hostName,roles,short,states,type Entry,type Task,type View} from "./co"
import CoDecision,{Change,Lessons,type Op} from "./CoDecision"
import CoGraph from "./CoGraph"
import CoWorker,{active,available} from "./CoWorker"
import {Evidence} from "./CoPlan"
import {MemoryEvidence} from "./CoMemory"
import {useOperationGuard} from "./Receiver"

export const views:View[]=["tasks","session","context","creation"]
const tabs={tasks:["任务",ClipboardCheck],session:["会话",MessagesSquare],context:["上下文",Network],creation:["成果",FileText]} as const
const stages=["active","review","waiting","approved","archived"]
const stepLabels=["并行交付","独立复核","负责人验收","执行","归档"]
const hints:Record<string,string>={
  active:"等待两项交付。领取只表示收到了材料，提交后才能复核。",
  partial_stop:"一项已停止，另一项仍可按原授权继续。两份成果无法交齐，恢复请建立新修订。",
  execution_stopped:"本轮没有可继续的执行项。阅读授权仍然有效，恢复执行请建立新修订。",
  action_cancelled:"负责人已取消待执行操作。原验收记录保留，未更新项目进度。",
  review:"两项已交齐，等待独立复核人对照原件检查。",
  waiting:"复核已通过，请负责人核对影响范围，决定批准或退回。",
  approved:"已批准，等待负责人执行。此时项目尚未改动。",
  returned:"本轮已关闭。负责人可以按意见建立新修订。",
  revoked:"本轮授权已撤回，原有操作已停止。",archived:"已归档。成果与经验在原授权范围和期限内可读。",
  blocked:"授权或依据发生变化，先核对原因，再由负责人发起新修订。"
}

export function Badge({value}:{value:string}){
  const kind=["archived","submitted","reviewed"].includes(value)?"ok":
    ["returned","withdrawn","expired","revoked","cancelled","blocked","uncertain"].includes(value)?"bad":
    ["review","waiting","approved","waiting_input","partial_stop","execution_stopped","action_cancelled"].includes(value)?"warn":"live"
  return <span className={"co-badge "+kind}>{states[value]||value}</span>
}
function actor(t:Task,id:string){
  return Object.values(t.people||{}).find(v=>v.id===id)?.name||"成员 "+id.slice(-5)
}
type Show=(mode:Op|"work",r?:Entry)=>void
function Assignment({task:t,item:r,show,output}:{task:Task,item:Entry,show:Show,output:()=>void}){
  const {me}=useApp()
  const own=r.mine&&!r.detached, owner=t.role==="owner"
  const live=own&&!r.stopped&&!r.waiting_first&&t.effective==="active"&&t.enabled&&!r.issue
  const handle=r.resumable
  return <article className="co-panel co-form co-slot">
    <div className="co-row">
      <span className="co-tag"><GitBranch size={15}/>{roles[r.slot]} · {hostName(r.host)}</span>
      <Badge value={r.detached?"revoked":r.stopped?"paused":r.expired?"expired":r.status}/>
    </div>
    <div><h3>{r.deliverable}</h3><small>{actor(t,r.actor)}{r.mine?"（我）":""}　{r.device||""}</small></div>
    {r.issue?<p className="co-error">{r.issue}</p>:r.receipt?<div className="co-mini">
      <div>第 {r.attempt} 次领取 · {r.receipt.included.length} 条会话 · {r.receipt.omitted.length} 条省略</div>
      <div>交接摘要　<code>{short(r.receipt.projection)}</code></div>
      {r.target&&<div>接收记录　<code>{r.target}</code></div>}
      {r.native&&<div>执行端声明　<code>{short(r.native)}</code></div>}
    </div>:<small>{r.stopped?"本轮已停止":r.waiting_first?"尚未到验证环节":r.status==="offered"?"等待执行者核对并领取":"仅当事人可见交接详情"}</small>}
    {r.upstream_stopped&&<p className="co-notice">第一项已停止，本轮无法继续验证。请负责人建立新修订。</p>}
    {r.waiting_first&&!r.stopped&&t.state==="active"&&<p className="co-notice">等待第一项提交，再领取对应版本的验证任务。</p>}
    {t.validate_first&&r.slot==="proposal"&&r.output&&!r.withdrawn&&<small>验证对象　{r.output} · {short(r.sha)}</small>}
    {live&&r.host!=="manual"&&available(r)&&/^co_[0-9a-f]+$/.test(t.id)&&<details>
      <summary>在本机使用 {hostName(r.host)} 桥接</summary>
      <p>先在已登录的桥接目录中核实指派。选择桥接时，请在本机继续领取。</p>
      <pre>python edone_collab.py get {t.id}{"\n"}python edone_collab.py preview {t.id} {r.slot} --help</pre>
      <small>本机自动生成仅输出文字。需要改代码或运行程序时，请在已获授权的原生环境完成，再从领取端提交。模型调用需另行授权并计费。</small>
    </details>}
    {active(r)&&<small>领取有效至 {textDate(r.lease!,true)} · 最后更新 {textDate(r.updated!,true)}</small>}
    {live&&active(r)&&(!handle||r.expired||r.status==="uncertain")&&<p className="co-notice">
      {r.expired||r.status==="uncertain"?"请负责人先向原设备核实，释放后再领取。":"请从领取时的网页标签页或本机工具继续。若原端无法恢复，请负责人核实并释放。"}</p>}
    <div className="co-tools">
      {r.stopped&&!r.detached&&<small>本轮已停止执行，阅读授权不变。恢复执行请建立新修订。</small>}
      {own&&t.enabled&&!r.issue&&((r.stopped&&t.state==="active")||(t.state==="blocked"&&t.slots.some(s=>s.detached)))&&
        (available(r)||active(r)&&handle&&!r.expired&&r.status!=="uncertain")&&
        <Btn onClick={()=>show("work",r)}>查阅本人依据</Btn>}
      {live&&available(r)&&can(me,"collab.claim")&&<Btn tone="primary" onClick={()=>show("work",r)}>预检并领取</Btn>}
      {live&&active(r)&&handle&&!r.expired&&r.status!=="uncertain"&&<Btn tone="primary" onClick={()=>show("work",r)}>执行与交付</Btn>}
      {r.content&&<Btn icon={FileCheck2} onClick={output}>查看成果</Btn>}
      {owner&&t.enabled&&active(r)&&t.state==="active"&&can(me,"collab.release")&&<Btn onClick={()=>show("release",r)}>核实后释放</Btn>}
      {owner&&!r.detached&&!r.stopped&&r.status!=="submitted"&&(t.state==="active"||t.state==="blocked"&&active(r))&&can(me,"collab.stop_run")&&<Btn onClick={()=>show("stop_run",r)}>停止本项执行</Btn>}
      {own&&t.state==="blocked"&&active(r)&&handle&&!r.expired&&r.status!=="uncertain"&&can(me,"collab.signal")&&
        <Btn tone="danger" onClick={()=>show("cancel_run",r)}>停止我的执行</Btn>}
      {own&&r.output&&!r.withdrawn&&can(me,"collab.withdraw")&&<Btn tone="quiet" onClick={()=>show("withdraw",r)}>撤回成果</Btn>}
      {(!r.detached&&(owner||own)&&can(me,"collab.revoke"))&&<Btn icon={Unlink} tone="quiet" onClick={()=>show("detach",r)}>解除授权</Btn>}
    </div>
  </article>
}
function Ledger({task:t}:{task:Task}){
  const spent=t.expenses
  return <div className="co-panel co-form">
    <div className="co-row"><h3>本轮用量</h3><small>{spent.attempts} 次领取 · {spent.active} / {t.parallel} 并发</small></div>
    <progress aria-label="已预留任务额度" value={spent.reserved} max={t.budget}/>
    <div className="co-row"><span>已预留 {fmt(spent.reserved)} / {fmt(t.budget)}</span><span>执行端已报 {fmt(spent.reported)}</span></div>
    <small>按交接字节和预留回复量控制，已预留额度不会因取消而退回。上报用量供核对，外部费用另计。</small>
  </div>
}
function Timeline({task:t}:{task:Task}){
  return <aside className="co-panel co-history">
    <div className="co-row"><h3><History size={17}/> 活动记录</h3><small>最新在前</small></div>
    <ol>{t.events.map(v=><li key={v.seq}>
      <b>{v.slot?roles[v.slot]+" · ":""}{actions[v.event]||v.event}</b>
      <small>{actor(t,v.actor)} · {textDate(v.moment,true)}</small>
    </li>)}</ol>
  </aside>
}
function Source({task:t}:{task:Task}){
  return <div className="co-stack">
    <div className="co-panel co-form">
      <div className="co-row"><h3><MessagesSquare size={17}/> 来源会话 · v{t.source?.version}</h3>
        {t.role==="owner"&&<a className="link" href={linkTo("context",{session:t.source?.id})} target="_blank" rel="noreferrer">在上下文地图核对原件 <ArrowUpRight size={14}/></a>}</div>
      <small>{t.source?.scope==="team"?"团队已发布":"仅选中条目"} · {t.source?.total} 条记录 · 摘要 {short(t.source?.sha)}</small>
      {t.evidence?.corrections?.map((c:Obj)=><div className="co-notice" key={c.by}><b>E{c.by} 取代 E{c.previous}</b>　{c.resolution}</div>)}
      {t.selected?<><p>委派选中 {t.selected.length} 条会话和 {t.knowledge?.length} 段知识。接收情况见每项回执。</p>
        <MemoryEvidence index={t.memory}/>
        <Evidence items={t.selected} docs={t.knowledge||[]}/></>:<p>执行者可在「任务」中按本人分工预检材料，已领取者从原执行端重读。</p>}
    </div>
    <div className="co-grid">{t.slots.map(r=><section key={r.slot} className="co-panel co-form">
      <h3>{r.deliverable} · 领取回执</h3>
      {r.receipt?<><small>{r.device} · {short(r.receipt.projection)} · {fmt(r.receipt.bytes)} 字节</small>
        <div>收到　{r.receipt.included.map(n=>"E"+n).join("、")}</div>
        <div>省略　{r.receipt.omitted.map(n=>"E"+n).join("、")||"无"}</div>
        <small>交接回执只证明取件，不能证明模型已遵循全部要求。</small></>:<small>暂无可见回执</small>}
    </section>)}</div>
  </div>
}
function Creation({task:t}:{task:Task}){
  const {toast}=useApp()
  const [busy,wait]=useState("")
  const guard=useOperationGuard()
  async function file(item:Entry,f:Obj){
    const current=guard()
    wait(f.id)
    try{await getFile(t,item,f,current)}catch(e){if(current())toast(errText(e),"err")}
    finally{wait("")}
  }
  return <div className="co-stack">
    <div className="co-panel co-form"><h3>验收标准</h3><pre>{t.purpose}</pre>
      {!!t.required_terms?.length&&<p>逐字要求　{t.required_terms.join("　/　")}</p>}
      <small>页面按文字显示成果。下载到本地后，请先核对来源再打开可运行的文件。</small></div>
    <div className="co-grid">{t.slots.map(r=><article className="co-panel co-form" key={r.slot}>
      <div className="co-row"><h3>{r.deliverable}</h3><Badge value={r.withdrawn?"withdrawn":r.status}/></div>
      {r.content&&r.meta?<>
        <small>{actor(t,r.actor)} · {r.meta.format} · {short(r.sha)}</small>
        {r.meta.validates&&<small>核对第一项成果　{r.meta.validates.id} · {short(r.meta.validates.sha)}</small>}
        <pre className="co-result">{r.content}</pre><b>执行端验证记录</b><pre>{r.meta.validation}</pre>
        <div className="co-tools">
          <Btn icon={Download} onClick={()=>download(r.content!,t.id+"-"+r.slot+"-v"+t.revision+({markdown:".md",html:".html",csv:".csv"}[String(r.meta?.format)]||".txt"))}>保存成果</Btn>
          {r.meta.files.map((f:Obj)=><Btn icon={Download} onClick={()=>file(r,f)} key={f.id} disabled={!!busy} loading={busy===f.id}>{f.filename} · {bytes(f.size)}</Btn>)}
        </div>
      </>:<small>{r.issue||"当前没有可供查阅的成果"}</small>}
    </article>)}</div>
    {t.state==="archived"&&!t.issues.length&&<Lessons task={t}/>}
  </div>
}

function Versions({task:t}:{task:Task}){
  const [selected,set]=useState(0)
  const state=useLoad(()=>co("revision",{id:t.id,version:selected}),[t.id,selected],!!selected)
  if(!t.revisions||t.revision===1)return null
  const current=t.revisions.find(r=>r.version===selected)
  return <details className="co-panel">
    <summary><FileClock size={16}/> 旧修订及关闭记录</summary>
    <div className="co-form">
      <select aria-label="查看旧修订" value={selected} onChange={e=>set(Number(e.target.value))}>
        <option value={0}>选择版本</option>{t.revisions.filter(r=>r.version!==t.revision).map(r=>
          <option key={r.version} value={r.version}>v{r.version} · {r.title}</option>)}</select>
      {state.error&&<p className="co-error">{state.error}</p>}
      {state.data&&state.data.version===selected&&current&&<>
        <p>{state.data.reason} · {short(state.data.basis)}</p>
        {current.review_note&&<pre>复核意见　{current.review_note}</pre>}
        {current.decision_note&&<p>验收意见　{current.decision_note}</p>}
        {state.data.outputs.map((r:Obj)=><small key={r.id}>{roles[r.slot]} · {actor(t,r.actor)} · {short(r.sha)} · {textDate(r.created,true)} {r.withdrawn?"已撤回":""}</small>)}
      </>}
    </div>
  </details>
}
export default function CoDetail({task:t,view,navigate,revise,reload,scroll,dialog,show,disconnected}:{
  task:Task,view:View,navigate:(v:View)=>void,revise:()=>void,reload:()=>void,scroll:()=>void,dialog?:{mode:Op|"work",slot?:Entry},
  show:(mode?:Op|"work",slot?:Entry)=>void,disconnected:boolean}){
  const {me}=useApp()
  const end=()=>{show();reload()}
  const owner=t.role==="owner"
  const stage=stages.indexOf(t.state)
  const enabled=t.enabled&&!disconnected
  const sign=enabled&&!!t.seal&&t.effective!=="blocked"
  const has=!!t.people
  const effect=t.display||t.effective
  const allDone=t.slots.filter(v=>v.status==="submitted"&&!v.issue).length
  return <>
    <div className="co-banner">
      <div className="co-row">
        <div className="co-tools"><Badge value={effect}/><b>{roles[t.role]} · 第 {t.revision} 版</b>
          {has&&<small>提交 {allDone}/2 · 授权至 {textDate(t.expires,true)}</small>}</div>
        <div className="co-tools">
          {sign&&effect==="review"&&t.role==="reviewer"&&can(me,"collab.review")&&<Btn tone="primary" icon={ClipboardCheck} onClick={()=>show("review")}>开始复核</Btn>}
          {sign&&effect==="waiting"&&owner&&can(me,"collab.decide")&&<Btn tone="primary" icon={ShieldCheck} onClick={()=>show("decide")}>核对并验收</Btn>}
          {sign&&effect==="approved"&&owner&&can(me,"collab.execute")&&<Btn tone="primary" icon={Archive} onClick={()=>show("execute")}>执行已批准操作</Btn>}
          {owner&&t.state==="approved"&&t.action?.state==="pending"&&can(me,"collab.cancel_action")&&<Btn onClick={()=>show("cancel_action")}>取消待执行操作</Btn>}
          {owner&&t.draft&&enabled&&t.state!=="archived"&&<Btn icon={RefreshCw} onClick={revise}>建立新修订</Btn>}
          {owner&&can(me,"context.removals")&&<a href={linkTo("work",{tab:"memory",view:"removals",receipt:t.id})}>本任务撤回回执</a>}
          {owner&&can(me,"collab.revoke")&&!t.reason&&<Btn tone="quiet" onClick={()=>show("revoke")}>撤回整轮授权</Btn>}
        </div>
      </div>
      <p>{effect==="active"&&t.validate_first?"先完成第一项，再对照成果编号和摘要提交验证记录。":hints[effect]}</p>
      {t.rework&&<div className="co-notice">本轮对外修订要求<pre>{t.rework}</pre></div>}
      {has&&<ol className="co-progress">{stepLabels.map((s,i)=><li key={s} className={stage===i?"current":stage>i?"passed":""} aria-current={stage===i?"step":undefined}>
        <span>{stage>i?<Check size={13}/>:i+1}</span>{i===0&&t.validate_first?"执行与验证":s}{i<4&&<ChevronRight size={15}/>}</li>)}</ol>}
    </div>
    {t.issues.length>0&&<div className="co-error" role="alert">{t.issues.map((v,i)=><p key={i}>{v}</p>)}</div>}
    {t.reason&&<p className="co-notice">关闭记录　{t.reason}</p>}
    {has&&<nav aria-label="协作视图" className="co-tabs">{views.map(v=>{
      const [title,Icon]=tabs[v]
      return <button key={v} aria-current={view===v?"page":undefined} onClick={()=>navigate(v)}><Icon size={16}/>{title}</button>
    })}</nav>}
    {has&&view==="session"&&<Source task={t}/>}
    {has&&view==="context"&&<CoGraph task={t}/>}
    {has&&view==="creation"&&<Creation task={t}/>}
    {(!has||view==="tasks")&&<div className="co-body">
      <div className="co-stack">
        {has&&<>
          <div className="co-panel co-form">
            <div className="co-row"><h3>协作目标</h3><small>负责人 {t.people?.owner.name}　·　复核人 {t.people?.reviewer.name}</small></div>
            <pre>{t.purpose}</pre>
            <div className="co-row"><small>本轮依据 {short(t.basis)} · {t.progress==null?"仅归档":`计划写入进度 ${t.progress}%`}</small>
            <a className="link" href={linkTo("project",{project:t.project})} target="_blank" rel="noreferrer">查看项目 <ArrowUpRight size={14}/></a></div>
          </div>
          <div className="co-grid">{t.slots.map(r=><Assignment key={r.slot} task={t} item={r} show={show} output={()=>{navigate("creation");scroll()}}/>)}</div>
          {t.review&&<div className="co-panel co-form">
            <b>复核{t.review.approved?"通过":"退回"}</b>{t.review.note&&<pre>{t.review.note}</pre>}
            {t.decision&&<span>负责人{t.decision.approved?"批准":"退回"}　{t.decision.note}</span>}
          </div>}
          {t.action&&<Change preview={t.action.preview}/>}
          {t.action?.result&&<div className="co-notice"><Check size={16}/> 已执行　{t.action.id} · 项目版本 {t.action.result.project_revision} · {textDate(t.action.result.completed,true)}</div>}
          <Ledger task={t}/>
        </>}
        <Versions task={t}/>
      </div>
      <Timeline task={t}/>
    </div>}
    {dialog&&(dialog.mode==="work"?<CoWorker task={t} slot={dialog.slot!} close={end} done={end}/>:
      <CoDecision task={t} kind={dialog.mode} slot={dialog.slot} close={end} done={end}/>)}
  </>
}
