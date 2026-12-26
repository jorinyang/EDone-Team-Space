import {useRef,useState} from "react"
import {Archive,Check,FileCheck2,Undo2} from "lucide-react"
import {Btn,can,errText,type Obj,Sheet,textDate,useApp,useDebounce,useLoad} from "./lib"
import {co,download,hex,keyOf,roles,short,states,ticket,type Entry,type Task} from "./co"
import {Changes,Evidence} from "./CoPlan"
import {MemoryEvidence} from "./CoMemory"
import {useOperationGuard} from "./Receiver"

export type Op="review"|"decide"|"execute"|"release"|"withdraw"|"revoke"|"detach"|"stop_run"|"cancel_action"|"cancel_run"
type Props={kind:Op,task:Task,slot?:Entry,close:()=>void,done:()=>void}
const labels:Record<Op,string>={review:"独立复核",decide:"负责人验收",execute:"执行已批准操作",release:"核实后释放",
  cancel_run:"停止我的执行",stop_run:"停止本项执行",cancel_action:"取消待执行操作",withdraw:"撤回本人成果",revoke:"撤回整轮授权",detach:"解除单项授权"}
export function Change({preview}:{preview:Obj}){
  const op=preview.action
  return <section className="co-panel co-form">
    <div className="co-row"><b>{op.title}</b><small>项目版本 {op.revision} · 依据 {short(preview.basis)}</small></div>
    {op.operation==="project.progress"?
      <p className="co-notice">归档本轮并更新项目进度　<b>{op.before}% → {op.progress}%</b>。目标状态为{op.status==="completed"?"已完成":"进行中"}，记录日期 {op.as_of}。项目中不写入成果正文。</p>:
      <p>归档本轮，项目进度保持 {op.before}%。</p>}
    <Changes items={preview.changes}/>
    <small>{preview.review_export?"本轮曾授权复核人导出文字核对包":"本轮未开放文字核对包导出"} · 仅本轮指定成员可访问任务</small>
    {preview.outputs.map((r:Obj)=><div key={r.slot} className="co-row"><span>{roles[r.slot]} · 第 {r.attempt} 次</span><code>{short(r.sha)}</code></div>)}
    <small>材料范围截至 {textDate(preview.expires,true)} · 成果集合 {short(preview.seal)}</small>
  </section>
}

function ReviewPack({task:t}:{task:Task}){
  const {me}=useApp()
  const [checked,check]=useState(false),[busy,wait]=useState(false),[error,fail]=useState("")
  const guard=useOperationGuard()
  if(!t.review_export||t.role!=="reviewer"||!can(me,"collab.review_pack"))return null
  async function save(){
    if(busy||!checked)return
    const current=guard()
    wait(true);fail("")
    try{
      const result=await co("review_pack",{...keyOf(t),seal:t.seal,confirmed:true})
      if(await hex(result.body)!==result.sha)throw Error("核对包内容变化，请重新打开复核")
      if(!current())return
      download(result.body,"review-v"+t.revision+"-"+short(result.sha)+".json","application/json")
      check(false)
    }catch(e){fail(errText(e))}
    finally{wait(false)}
  }
  return <details className="co-panel">
    <summary>用 Codex 辅助检查</summary>
    <div className="co-form">
      <p>导出选中的会话原文、纠偏、知识、两份交付正文和验证记录。附件仅含大小和摘要，请另外验证。文件可能含客户信息，撤回无法清除本地副本。</p>
      {t.memory&&<p>文件记忆只导出常驻要求与段落摘要，不含选段正文和受管地址。请在本页按段读取原文。</p>}
      <p>仅在获得外发授权后，才可将文件交给获准使用的 Codex。建议逐条查证它指出的问题，再由你填写复核意见。</p>
      <label className="co-check"><input type="checkbox" checked={checked} onChange={e=>check(e.target.checked)}/>确认在本机保存本轮文字核对包，并按授权范围使用</label>
      <Btn type="button" disabled={!checked||busy} onClick={save} loading={busy}>下载文字核对包</Btn>
      {error&&<p role="alert" className="co-error">{error}</p>}
    </div>
  </details>
}

export default function CoDecision({kind,task:t,slot:r,close,done}:Props){
  const {toast}=useApp()
  const [note,write]=useState(""),[approve,decide]=useState("")
  const [facts,fact]=useState(false),[out,checkOut]=useState(false),[checked,confirm]=useState(false)
  const [error,fail]=useState(""),[busy,wait]=useState(false)
  const lock=useRef(false),guard=useOperationGuard()
  const review=kind==="review", accept=kind==="decide", execution=kind==="execute", revoke=kind==="revoke"||kind==="detach"
  const sign=approve==="yes"
  const [assistance,suggest]=useState(""),[retest,verify]=useState(""),[limits,qualify]=useState("")
  const reviewNote=[note.trim(),assistance.trim()&&"辅助检查建议　"+assistance.trim(),
    retest.trim()&&"人工复验记录　"+retest.trim(),limits.trim()&&"尚未验证　"+limits.trim()].filter(Boolean).join("\n")
  const preview=useLoad(()=>co("acceptance",keyOf(t)),[t.id,t.revision],accept)
  const ready=checked&&(!review||!!note.trim()&&reviewNote.length<=2000)&&
    (!review||!sign||facts&&out)&&(!review&&!accept||!!approve)&&
    (!accept||preview.data?.preview?.seal===t.seal&&!!t.seal&&!preview.loading&&!preview.error)
  const prompt:Record<Op,string>={
    cancel_run:"本轮已阻断，停止当前领取并隔离在途结果。本项将无法继续提交。",
    stop_run:"仅停止本轮此项执行，保留阅读权限和其他分工。原执行端将隔离在途结果，预留额度继续计入。恢复需建立新修订。",
    cancel_action:"只取消这次获批的操作。保留成果及其阅读权限，项目进度不变。重新执行需要新修订。",
    release:"已向原设备核实结果与实际消耗，确认原执行已停止。旧尝试失效，预留额度继续计入。",
    withdraw:"撤回后不再允许读取本成果，待执行操作随之取消。已完成的写入不会回滚。",
    detach:"解除后该项不能继续使用交接材料，待执行操作会取消。受管端将收到移除指令，导出文件需单独处理。",
    revoke:"停止本轮全部授权和待执行操作。向受管端发出移除指令，已执行的写入不会回滚。",
    review:sign?"同意将两份成果一起交给负责人验收。":"退回本轮，请负责人根据意见发起修订。",
    decide:sign?"批准上述变更，稍后单独确认执行。":"退回本轮，保留原因，不改动项目。",
    execute:"确认立即按上述范围执行，完成后保留操作回执。"
  }
  async function submit(){
    if(lock.current||!ready)return
    const current=guard()
    lock.current=true;wait(true);fail("")
    try{
      if(kind==="cancel_run"&&r){
        const key=ticket(r.actor,t.id,r.slot)
        const handle=sessionStorage.getItem(key)?.split(".")[0]
        if(!r.run||r.seq==null||!handle)throw Error("请在原标签页停止，或请负责人停止本项执行。")
        await co("signal",{lease:{id:r.run,revision:t.revision,attempt:r.attempt,seq:r.seq+1,handle},status:"cancelled"})
        if(!current()||sessionStorage.getItem(key)?.split(".")[0]!==handle)return
        sessionStorage.removeItem(key)
        toast("已停止当前执行");done();return
      }
      let args:Obj={}
      switch(kind){
        case "review":args={passed:sign,note:reviewNote,seal:t.seal,checked_facts:facts,checked_outputs:out};break
        case "decide":args={captured:preview.data.preview.captured,proof:preview.data.proof,approve:sign,note,confirmed:true};break
        case "execute":args={action:t.action!.id,proof:t.decision!.proof,confirmed:true};break
        case "stop_run":args={slot:r!.slot,attempt:r!.attempt,confirmed:true};break
        case "cancel_action":args={action:t.action!.id,confirmed:true};break
        case "release":args={slot:r!.slot,attempt:r!.attempt,reconciled:true};break
        case "withdraw":args={slot:r!.slot,output:r!.output};break
        default:args={reason:note,slot:r?.slot}
      }
      const result=await co(revoke?"revoke":kind,{...keyOf(t),...args})
      if(!current())return
      toast(kind==="cancel_action"?"已取消执行，验收记录保留":result.state?states[result.state]||"已处理":"操作已记录");done()
    }catch(e){fail(errText(e))}
    finally{lock.current=false;wait(false)}
  }
  return <Sheet title={labels[kind]} subtitle={t.title+" · 第 "+t.revision+" 版"} onClose={close} noClose={busy} wide={review||accept||execution} modal>
    <form className="co co-form" onSubmit={e=>{e.preventDefault();void submit()}}>
      {r&&<div className="co-row"><b>{r.deliverable}</b><small>{r.device} · {states[r.status]}</small></div>}
      {(review||accept)&&<>
        {review&&<><Changes items={t.changes}/><ReviewPack task={t}/></>}
        <h3>原始要求和交付标准</h3><pre>{t.purpose}</pre>
        {t.evidence?.corrections.map((x:Obj)=><p key={x.by} className="co-notice">E{x.by} 取代 E{x.previous}　{x.resolution}</p>)}
        {t.rework&&<div className="co-notice">本轮对外修订要求<pre>{t.rework}</pre></div>}
        <MemoryEvidence index={t.memory}/>
        <Evidence items={t.selected||[]} docs={t.knowledge||[]}/>
        {!!t.required_terms?.length&&<p>指定核对原文　{t.required_terms.join("　/　")}</p>}
        {t.slots.map(item=><section className="co-panel co-form" key={item.slot}>
          <div className="co-row"><b>{item.deliverable}</b><small>{item.host} · {short(item.sha)}</small></div>
          {item.meta?.validates&&<small>本项验证第一项　{item.meta.validates.id} · {short(item.meta.validates.sha)}</small>}
          <pre>{item.content}</pre>
          <small>执行者提供的验证记录</small><pre>{item.meta?.validation}</pre>
          {!!item.meta?.files.length&&<p className="co-notice">含 {item.meta.files.length} 个附件，请在「成果」页下载并核对。</p>}
        </section>)}
        {accept&&<>
          <b>复核意见</b><pre>{t.review?.note}</pre>
          {preview.loading?<small>正在重新核验项目与成果…</small>:preview.error?<p role="alert" className="co-error">{preview.error}</p>:preview.data&&<>
            <Change preview={preview.data.preview}/>
            {preview.data.preview.seal!==t.seal?<p className="co-error">成果已变化，请重新打开任务。</p>:
            <small>本次预览有效至 {textDate(preview.data.preview.captured+600,true)}</small>}
          </>}
          <Btn type="button" disabled={busy||preview.loading} onClick={()=>{preview.refresh();confirm(false)}}>重新核验</Btn>
        </>}
        <div className="co-pills">
          <button type="button" aria-pressed={sign} onClick={()=>{decide("yes");confirm(false)}}>{review?"复核通过":"批准"}</button>
          <button type="button" aria-pressed={approve==="no"} onClick={()=>{decide("no");confirm(false)}}>退回修改</button>
        </div>
        {review&&sign&&<>
          <label className="co-check"><input type="checkbox" checked={facts} onChange={e=>fact(e.target.checked)}/>已对照原件核对用户要求、纠偏和全部约束</label>
          <label className="co-check"><input type="checkbox" checked={out} onChange={e=>checkOut(e.target.checked)}/>已独立验证两项成果及附件，检查一致性与验收标准</label>
        </>}
      </>}
      {(execution||kind==="cancel_action")&&<><Change preview={t.action!.preview}/><p>批准意见　{t.decision!.note}</p></>}
      {(review||accept||revoke)&&<label>{revoke?"操作原因":review?"复核意见":"验收意见"}
        <textarea rows={3} value={note} onChange={e=>{write(e.target.value);confirm(false)}} required maxLength={review?2000:140}/></label>}
      {review&&<>
        <details className="co-panel"><summary>补充复验证据与边界</summary>
          <div className="co-form">
            <small>选填。仅你和负责人可见，修订时由负责人另写外发要求。请勿填写密钥或客户隐私。</small>
            <label>辅助检查建议<textarea rows={2} maxLength={1500} value={assistance} onChange={e=>{suggest(e.target.value);confirm(false)}}
              placeholder="如有使用 Codex 等工具，写下待查证的问题"/></label>
            <label>人工复验记录<textarea rows={2} maxLength={1500} value={retest} onChange={e=>{verify(e.target.value);confirm(false)}}
              placeholder="如何复现，核对了哪些原件，结论如何"/></label>
            <label>尚未验证<textarea rows={2} maxLength={1500} value={limits} onChange={e=>{qualify(e.target.value);confirm(false)}}
              placeholder="还需要谁在哪种环境验证"/></label>
          </div>
        </details>
        <small className={reviewNote.length>2000?"co-error":""}>复核记录共 {reviewNote.length} / 2000 字{reviewNote.length>2000?"，请精简后提交":""}</small>
      </>}
      {(!(review||accept)||approve)&&<label className="co-check"><input type="checkbox" checked={checked} onChange={e=>confirm(e.target.checked)}/>{prompt[kind]}</label>}
      {error&&<p className="co-error" role="alert">{error}</p>}
      <div className="co-end"><Btn type="button" disabled={busy} onClick={close}>取消</Btn>
        <Btn type="submit" icon={execution?Archive:sign?FileCheck2:Undo2} tone={execution||sign?"primary":"danger"} loading={busy} disabled={!ready||busy}>
          {review||accept?approve==="no"?"确认退回":review?"提交复核":"确认批准":labels[kind]}</Btn></div>
    </form>
  </Sheet>
}

export function Lessons({task:t}:{task:Task}){
  const {me,toast}=useApp()
  const [body,write]=useState(""),[exception,limit]=useState(""),[query,search]=useState("")
  const [busy,wait]=useState(false),[error,fail]=useState(""),[checked,confirm]=useState(false)
  const q=useDebounce(query)
  const data=useLoad(()=>co("lessons",{id:t.id,q}),[t.id,t.revision,q])
  async function update(lesson?:string,decision?:string){
    if(busy)return
    wait(true);fail("")
    try{
      await co(lesson?"moderate":"propose",{...keyOf(t),...lesson?{lesson,decision}:{body,exception,expires:t.expires}})
      if(!lesson){write("");limit("");confirm(false);search("")}
      toast("复盘已更新");data.refresh()
    }catch(e){fail(errText(e))}
    finally{wait(false)}
  }
  return <section className="co-panel co-form">
    <div className="co-row"><h3>任务复盘</h3><small>仅本轮有效成员可见 · 最迟 {textDate(t.expires,true)} 到期</small></div>
    <input type="search" aria-label="搜索复盘" value={query} onChange={e=>search(e.target.value)} placeholder="搜索已核准的经验或反例"/>
    {data.error&&<p className="co-error">{data.error}</p>}
    {data.data?.items.map((v:Obj)=><div key={v.id} className="co-line co-form">
      <b>{v.state==="approved"?"已核准":"待核对"} · {v.body}</b><span>不适用情形　{v.exception}</span>
      {can(me,"collab.moderate")&&<div className="co-end">
        {t.role==="reviewer"&&v.state==="pending"&&<>
          <Btn onClick={()=>update(v.id,"approved")} disabled={busy} icon={Check}>核准</Btn>
          <Btn onClick={()=>update(v.id,"rejected")} disabled={busy}>拒绝</Btn></>}
        {(t.role!=="worker"||me.id===v.author)&&<Btn tone="quiet" disabled={busy} onClick={()=>update(v.id,"withdrawn")}>撤回经验</Btn>}
      </div>}
    </div>)}
    {t.role!=="reviewer"&&can(me,"collab.propose")&&<details>
      <summary>提交经验供复核</summary>
      <form className="co-form" onSubmit={e=>{e.preventDefault();if(checked)void update()}}>
        <label>适用经验<input maxLength={140} required value={body} onChange={e=>{write(e.target.value);confirm(false)}}/></label>
        <label>反例或边界<input maxLength={140} required value={exception} onChange={e=>{limit(e.target.value);confirm(false)}}/></label>
        <label className="co-check"><input type="checkbox" checked={checked} onChange={e=>confirm(e.target.checked)}/>确认没有带入敏感信息，核准后限本轮共享</label>
        <Btn type="submit" disabled={busy||!checked}>提交经验</Btn>
      </form>
    </details>}
    {error&&<p role="alert" className="co-error">{error}</p>}
  </section>
}
