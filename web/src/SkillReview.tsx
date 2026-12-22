import {useState} from "react"
import {ShieldCheck} from "lucide-react"
import {Btn,call,can,Empty,errText,Feedback,Field,formVals,linkTo,Obj,Pager,SearchBox,Sheet,Status,useApp,useDebounce,useTool} from "./lib"

const levels:Record<string,string>={pending:"待核实",verified:"团队精品",demo:"仅作演示"}
const fields=[["maintainer","维护人"],["scenario","适用场景"],["example_input","脱敏输入示例"],
              ["example_output","脱敏输出示例"],["outcome","复现方法和验收结果"]]

export function Evidence({r}:{r:Obj}){
  if(r.restricted)return <p className="warn">此版本的知识来源受限，仅供网页管理员复核。</p>
  if(!r.verified)return null
  return <div className="skill-proof">
    <h3><ShieldCheck size={17}/>团队精品</h3>
    {fields.map(([k,v])=><div key={k}><strong>{v}</strong><p>{r.verified[k]}</p></div>)}
  </div>
}

function Assess({r,close}:{r:Obj,close:(saved?:boolean)=>void}){
  const {me}=useApp()
  const [decision,setDecision]=useState(r.decision)
  const [confirmed,confirm]=useState(false)
  const [busy,setBusy]=useState(false),[error,setError]=useState("")
  const demo=decision==="demo",restoring=r.decision==="demo"&&!demo
  const mayWithdraw=can(me,"skill.withdraw")
  return <Sheet modal title={r.title} subtitle="按当前版本核对用途" noClose={busy} onClose={()=>close()}>
    <form className="stack" onSubmit={async e=>{
      e.preventDefault()
      if(!confirmed||busy)return
      const args=formVals(e.currentTarget)
      setBusy(true);setError("")
      try{
        await call("skill.review",{...args,id:r.id,revision:r.revision,decision,confirmed})
        close(true)
      }catch(ex){setError(errText(ex));setBusy(false)}
    }}>
      <p>{r.description}</p>
      <small className="wrap-text">{r.id} · {r.author} · {r.count} 个文件</small>
      {r.restricted&&<p className="warn">知识来源受限，不能列为团队精品。</p>}
      {r.sources.length>0&&<div className="row wrap">{r.sources.map((s:string,i:number)=>
        <a className="link" key={s} target="_blank" rel="noopener noreferrer" href={linkTo("kb",{doc:s})}>核对来源 {i+1} ↗</a>)}</div>}
      <Field label="核对后的用途"><select value={decision} onChange={e=>{setDecision(e.target.value);confirm(false);setError("")}}>
        {Object.entries(levels).map(([k,v])=><option key={k} value={k} disabled={(k==="verified"&&r.restricted)||(k==="demo"&&!mayWithdraw)}>{v}</option>)}
      </select></Field>
      {decision==="verified"&&<><p className="note">以下信息会展示给团队成员。示例请脱敏，不要填写凭证或私人资料。</p>
        {fields.map(([k,v])=><Field key={k} label={v}><textarea required rows={2} name={k} defaultValue={r.evidence[k]} maxLength={600}/></Field>)}</>}
      <Field label="判断依据" hint="仅管理员可见，最多 140 字"><textarea name="reason" maxLength={140} required rows={2} defaultValue={r.evidence.reason}/></Field>
      <p className={demo?"warn":"note"}>{demo?"网页和 MCP 将隐藏此版本并停止提供下载和资源读取。已下载的副本不会被删除。":restoring?"该版本将按原有权限恢复显示和下载。":"本次操作只更新用途和复核记录，不运行包内脚本。"}</p>
      <label className="check"><input type="checkbox" checked={confirmed} onChange={e=>confirm(e.target.checked)}/>我已核实用途、来源和影响，确认更新此版本。</label>
      {error&&<p className="warn" role="alert">{error}</p>}
      <div className="actions"><Btn disabled={busy} onClick={()=>close()}>取消</Btn>
        <Btn type="submit" tone={demo?"danger":"primary"} disabled={!confirmed} loading={busy}>{demo?"确认仅作演示":restoring?"按原权限恢复":"保存用途"}</Btn></div>
    </form>
  </Sheet>
}

export function SkillReview({close}:{close:()=>void}){
  const {me,toast}=useApp()
  const [decision,setDecision]=useState("all"),[query,setQuery]=useState(""),[offset,setOffset]=useState(0)
  const [selected,select]=useState<Obj|null>(null)
  const q=useDebounce(query),limit=12,state=useTool("skill.review_list",{q,offset,decision,limit})
  return <Sheet wide title="能力用途复核" subtitle="管理员 · 按版本处理" onClose={close}>
    <div className="stack">
      <p className="note">新导入或上传的能力默认为待核实。标为仅作演示后，可在这里按原编号查找并恢复。</p>
      <div className="review-filter">
        <SearchBox placeholder="按名称、说明或编号查找" value={query} onChange={v=>{setQuery(v);setOffset(0)}}/>
        <select value={decision} aria-label="按用途筛选" onChange={e=>{setDecision(e.target.value);setOffset(0)}}>
          <option value="all">全部用途</option>{Object.entries(levels).map(([k,v])=><option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      <Feedback state={state} empty={state.data?.total===0}><Empty title="未找到匹配的能力"/></Feedback>
      {state.data?.items.map((r:Obj)=><div key={r.id} className="review-skill">
        <div>
          <div className="row wrap"><strong>{r.title}</strong><Status tone={r.decision==="verified"?"green":"blue"}>{levels[r.decision]}</Status>{r.restricted&&<Status tone="amber">受限</Status>}</div>
          <small>{r.id} · {r.author}</small><p className="clamp">{r.description}</p>
        </div>
        {r.decision==="demo"&&!can(me,"skill.withdraw")?<small>恢复需下架权限</small>:
          <Btn onClick={()=>select(r)}>{r.decision==="demo"?"复核与恢复":"核对"}</Btn>}
      </div>)}
      <Pager limit={limit} total={state.data?.total||0} offset={offset} onPage={setOffset}/>
    </div>
    {selected&&<Assess r={selected} close={saved=>{
      select(null)
      if(saved){
        if(state.data?.items.length===1&&offset)setOffset(0)
        state.refresh();toast("已更新当前版本的用途")
      }
    }}/>}
  </Sheet>
}
