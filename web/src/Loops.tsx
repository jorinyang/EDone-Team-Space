import ComputeAssist from "./ComputeAssist"
import React,{useEffect,useRef,useState} from "react"
import {ArrowDown,ArrowRight,ArrowUp,BookCheck,ChevronRight,Clock3,FileCheck2,History,ListChecks,PenLine,Play,Plus,RefreshCw,ShieldCheck,Trash2,Workflow} from "lucide-react"
import {api,Btn,call,can,changeParams,linkTo,cls,Empty,Feedback,Field,formVals,Heading,IconBtn,Mono,Obj,param,Sheet,Status,Tabs,textDate,useAction,useApp,useLoad,useTool} from "./lib"
import "./admin.css"
import {ToolDisclosure} from "./ToolInfo"

const status:Obj={queued:'排队中',running:'执行中',waiting:'待复核',done:'已完成',stopped:'已停止',failed:'执行失败'}
const trigger:Obj={manual:'手动',daily:'每日',event:'事件'}
const actionNames:Obj={approved:'通过复核',declined:'停止',failed:'执行失败',approve:'人工复核'}
const tone:Obj={queued:'blue',running:'blue',waiting:'amber',done:'green',failed:'red'}
const proof={name:'知识材料入库复核',objective:'确认资料可追溯、可读取，并标明引用范围',rules:'填写资料编号，自动检查出处、类别、正文、归档与团队可见性。人工核对文字识别结果、原文及授权范围。本流程不修改原件。',required:['资料编号'],allowed:['kb.check','kb.read']}
const template={name:'项目调研 · 核对案例来源',objective:'为项目提案筛选适用的内部材料',rules:'检索项目关键词后复核原件、适用范围和引用限制。引用内部材料需先取得授权。',required:['项目关键词'],allowed:['kb.search','case.list']}
const isTemplate=(s:Obj)=>s.name===template.name&&s.required.includes("项目关键词")&&template.allowed.every(x=>s.allowed.includes(x))
const pretty=(v:any)=>JSON.stringify(v,null,2)
function argsFor(text:string,label:string){
  try{const v=JSON.parse(text||'{}');if(v&&typeof v==='object'&&!Array.isArray(v))return v}catch{}
  throw new Error(label+'须为 JSON 对象')
}
export function EditSpec({item,tools,close,saved}:{item:Obj,tools:Obj[],close:()=>void,saved:(s:Obj)=>void}){
  const form=useRef<HTMLFormElement>(null)
  const [selected,S]=useState<string[]>(item.allowed||[])
  const a=useAction()
  return <Sheet title={item.id?"修改标准":item.source?"核对知识标准草稿":"新建团队标准"} subtitle="所有成员可查看标准" onClose={close} wide>
    <form className="stack" ref={form} onSubmit={e=>{e.preventDefault()
      const f=formVals(e.currentTarget)
      a.run(()=>call("spec.save",{...f,allowed:selected,required:Array.from(new Set(f.required.split(/[，,\s、]+/).filter(Boolean))),id:item.id,revision:item.revision,source:item.source}),saved)
    }}>
      {item.source&&<div className="note stack tight"><strong>摘自《{item.title}》 · {item.label}</strong><span>已从当前段落摘出 {item.excerpts} 条参考内容。请核对规则、必填项和工具。保存后全团队可见，原件不会改动。</span></div>}
      {item.id&&<div className="warn">保存后版本将更新，使用旧版本的自动流程会暂停，等待负责人重新核对。</div>}
      <Field label="标准名称"><input name="name" autoFocus defaultValue={item.name} required maxLength={140}/></Field>
      <Field label="目标"><input name="objective" defaultValue={item.objective} required maxLength={140}/></Field>
      <Field label="执行与验收规则" hint="复核人按此说明判断结果。系统自动检查必填项、工具范围、版本与人工复核节点。"><textarea name="rules" defaultValue={item.rules} required rows={item.source?10:4} maxLength={4000}/></Field>
      <Field label="必填输入" hint="用顿号隔开。每日定时流程需留空，事件触发可用 id 和 event。"><input name="required" defaultValue={item.required?.join("、")} placeholder="项目关键词、负责人"/></Field>
      <b>允许使用的工具 · {selected.length}</b>
      <div className="tool-picker">
        {tools.map(t=><label className="check picker-line" key={t.name}>
          <input type="checkbox" checked={selected.includes(t.name)} onChange={e=>S(e.target.checked?[...selected,t.name]:selected.filter(v=>v!==t.name))}/>
          <span className="grow"><b>{t.name}</b><small>{t.description}</small></span>
          <Status tone={t.write?'amber':''}>{t.write?'写入':'只读'}</Status>
        </label>)}
      </div>
      <div className="actions"><ComputeAssist feature="standard" label="复核规则"
        text={()=>[...Object.values(formVals(form.current!)),selected.join('、')].join('\n')}/>
      <Btn onClick={close}>取消</Btn><Btn type="submit" tone="primary" disabled={!selected.length} loading={a.busy}>保存标准</Btn></div>
    </form>
  </Sheet>
}

function Run({flow,spec,close,saved}:{flow:Obj,spec:Obj,close:()=>void,saved:(id:string)=>void}){
  const a=useAction(),{toast}=useApp()
  const fields=Array.from(new Set<string>(spec.required||[]))
  const usedAs=(name:string,tool:string,arg:string)=>flow.steps.some((s:Obj)=>s.tool===tool&&s.args?.[arg]==="$input."+name)
  const numeric=(name:string)=>usedAs(name,"project.progress","progress")
  const [values,V]=useState<Obj>(()=>Object.fromEntries(fields.map(k=>[k,""])))
  const inputs=()=>Object.fromEntries(fields.map(k=>[k,numeric(k)&&values[k]!==""?Number(values[k]):String(values[k]).trim()]))
  const [advanced,A]=useState(false),[raw,R]=useState("")
  function switchMode(){
    if(!advanced){R(pretty(inputs()));A(true);return}
    try{
      const data=argsFor(raw,"运行输入")
      if(Object.keys(data).some(key=>!fields.includes(key))||fields.some(key=>Object.hasOwn(data,key)&&
        (numeric(key)?!(data[key]===""||Number.isInteger(data[key])):typeof data[key]!=="string"||data[key].trim()!==data[key]))){
        toast("这段输入包含自定义类型、空格或额外字段。请继续使用 JSON，或先还原输入。","err")
        return
      }
      V(Object.fromEntries(fields.map(k=>[k,Object.hasOwn(data,k)?String(data[k]):""])))
      A(false)
    }catch{toast("请先补全 JSON 对象。","err")}
  }
  return <Sheet title={flow.name} subtitle="运行前确认" onClose={close}>
    <form className="stack" onSubmit={e=>{e.preventDefault()
      a.run(async()=>call('workflow.run',{id:flow.id,inputs:advanced?argsFor(raw,"运行输入"):inputs()}),r=>saved(r.id))
    }}>
      <div className="flow-spec"><b>{spec.objective}</b><p>{spec.rules}</p></div>
      <StepStrip steps={flow.steps}/>
      <div className="spread wrap"><b>本次输入</b><Btn tone="quiet" onClick={switchMode}>{advanced?"返回表单":"高级 · JSON"}</Btn></div>
      {advanced?<Field label="输入对象" hint="数字与布尔值不需要引号。">
        <textarea name="inputs" required autoFocus rows={Math.max(4,fields.length+2)} value={raw} onChange={e=>R(e.target.value)}/>
      </Field>:fields.length?fields.map((name,i)=>{
        const percent=numeric(name)
        const doc=usedAs(name,"kb.check","id")||usedAs(name,"kb.read","id")
        return <Field key={name} label={name} hint={percent?"填 0 到 100 的整数。实际写入前，负责人还需复核。":doc?"在知识库打开原文，点击「资料检查 → 复制资料编号」。":undefined}>
          <input aria-label={name} type={percent?"number":"text"} min={percent?0:undefined} max={percent?100:undefined} step={percent?1:undefined} required autoFocus={!i} value={values[name]} onChange={e=>V({...values,[name]:e.target.value})} placeholder={percent?"例如 85":doc?"粘贴资料编号":"请输入"+name}/>
        </Field>
      }):<p>本次没有必填内容。请先核对执行参数。</p>}
      <details className="disclosure"><summary>查看执行参数</summary><Mono value={flow.steps}/></details>
      <Btn icon={Play} type="submit" tone="primary" loading={a.busy}>开始执行</Btn>
    </form>
  </Sheet>
}
function Review({r,flow,spec,close,done}:{r:Obj,flow:Obj,spec:Obj,close:()=>void,done:()=>void}){
  const {me}=useApp(),a=useAction()
  const [note,N]=useState('')
  const detail=useLoad(()=>api('/review/'+r.id),[r.id,r.status,r.cursor])
  const match=detail.data?.id===r.id&&detail.data?.status===r.status&&detail.data?.cursor===r.cursor
  const proposal=match?detail.data.preview:undefined,plan=detail.data?.plan
  const stale=flow.revision!==r.flow_rev||spec.revision!==r.spec_rev
  function decide(approve:boolean){a.run(()=>call("workflow.review",{id:r.id,approve,note,proof:approve?proposal?.proof:undefined}),done)}
  return <Sheet title={(plan?.workflow_name||flow.name)+' · '+status[r.status]} subtitle={textDate(r.started,true)+'　'+trigger[r.reason]+'触发'} onClose={close} wide>
    <div className="stack">
      {stale&&<p className="warn">工作流或标准已更新。这条记录对应流程 v{r.flow_rev}、标准 v{r.spec_rev}，当前版本不能沿用旧复核。</p>}
      {(plan||!stale)&&<><div className="flow-spec"><small>{plan?.spec_name||spec.name} · v{r.spec_rev}</small>
        <b>{plan?.objective||spec.objective}</b><p>{plan?.rules||spec.rules}</p></div>
        <StepStrip steps={plan?plan.steps.map((tool:string)=>({tool})):flow.steps}/></>}
      <details className="disclosure" open={r.status==='waiting'}><summary>本次输入</summary><Mono value={r.inputs}/></details>
      {r.timeline.map((v:Obj,i:number)=><div className="panel padded stack tight" key={i}>
        <div className="spread"><b>{v.step?v.step+'. ':''}{actionNames[v.action]||v.action}</b><small>{textDate(v.time,true)}</small></div>
        {v.note&&<p>{v.note}</p>}
        {v.output&&<><Mono value={v.output}/>
          <ResultLinks output={v.output} action={v.action}/>
        </>}
      </div>)}
      <Feedback state={detail}/>
      {r.status==='waiting'&&!stale&&can(me,'workflow.review')&&<>
        <div className="spread"><h3>本次复核</h3>
          <Btn className="sm" icon={RefreshCw} onClick={detail.refresh} disabled={detail.loading}>重新核对</Btn>
        </div>
        {match&&detail.data.blocked&&<p className="warn">{detail.data.blocked}。请核对权限或停止后修改并重新运行。</p>}
        {!match&&!detail.loading&&!detail.error&&<p className="warn">步骤已更新，请关闭窗口并刷新流程列表。</p>}
        {proposal&&(proposal.operation?<Proposal value={proposal.operation}/>:<p className="soft-text">这是最后一步。通过后流程结束，不会继续写入。</p>)}
      </>}
      {can(me,'workflow.review')&&['waiting','queued'].includes(r.status)&&<>
        <Field label="复核说明"><textarea value={note} rows={3} maxLength={4000} onChange={e=>N(e.target.value)}/></Field>
        <div className="actions end"><Btn tone="danger" disabled={a.busy} onClick={()=>decide(false)}>停止执行</Btn>
          {r.status==='waiting'&&<Btn tone="primary" disabled={stale||!proposal||detail.loading} loading={a.busy} onClick={()=>decide(true)}>通过并继续</Btn>}</div>
      </>}
    </div>
  </Sheet>
}
function Proposal({value:v}:{value:Obj}){
  const state:Obj={planned:'已计划',active:'进行中',review:'待验收',completed:'已完成',archived:'已归档',recorded:'已记录',cancelled:'已取消'}
  const kind:Obj={milestone:'里程碑',event:'公共日程',staff:'人员投入',resource:'项目资源'}
  const progress=(n:number|null)=>n==null?'进度未填':n+'%'
  const a=v.args||{}
  if(v.name==='approve')return <div className="panel padded">下一步仍需人工复核 · {v.note}</div>
  return <div className="panel padded stack tight">
    <div className="spread wrap"><b>{v.before?.title||v.name}</b><Status tone={v.write?'amber':'blue'}>{v.write?'通过后写入':'只读'}</Status></div>
    {v.note&&<p>{v.note}</p>}
    {v.name==='project.progress'?<>
      {v.before&&<p>原记录　{state[v.before.status]} · {progress(v.before.progress)} · {v.before.as_of||'日期未填'}</p>}
      <b>新记录　{state[a.status]} · {progress(a.progress)} · {a.as_of}</b>
    </>:v.name==='project.item.add'?<>
      <b>新增{kind[a.kind]} · {a.title}</b>
      <p>{[a.person,a.start,a.end,a.hours?a.hours+' 人时':'',state[a.status]].filter(Boolean).join(' · ')}</p>
      {a.note&&<p>{a.note}</p>}{a.url&&<p>{a.url}</p>}{a.source&&<p>资料编号 · {a.source}</p>}
    </>:<p>{v.description}</p>}
    <details className="disclosure" open={!v.before}><summary>实际执行参数 · {v.name}</summary><Mono value={a}/></details>
    {v.write&&<small>项目版本 v{v.revision}。项目发生变更后，本次复核将失效。</small>}
  </div>
}
function ResultLinks({output,action}:{output:Obj,action:string}){
  if(!output.ids?.length||!['case.list','kb.search'].includes(action))return null
  return <div className="actions">{output.ids.map((id:string,i:number)=>{
    const ca=action==='case.list',key=ca?'case':id.startsWith('m_')?'minute':'doc'
    return <a className="link" key={id+i} target="_blank" rel="noreferrer" href={'https://'+(ca?'case':'kb')+'.team.example.test/sso/login?next='+encodeURIComponent('/?'+key+'='+id)}>打开{ca?'案例':'资料'} {i+1}</a>
  })}</div>
}
export default function Loops(){
  const {me,toast}=useApp()
  const specs=useTool("spec.list"),flows=useTool("workflow.list",{},can(me,"workflow.list")),registry=useLoad(()=>api("/registry?summary=1"))
  const items:Obj[]=[...(specs.data?.items||[])].sort((a,b)=>Number(b.id===param("spec"))-Number(a.id===param("spec"))),work:Obj[]=flows.data?.items||[],runs:Obj[]=flows.data?.runs||[],tools:Obj[]=registry.data?.items||[]
  const [tab,T]=useState('specs'),[spec,U]=useState<Obj>(),[edit,E]=useState<Obj>(),[start,S]=useState<Obj>(),[rid,I]=useState('')
  const w=(id:string)=>work.find(v=>v.id===id)!,s=(id:string)=>items.find(v=>v.id===id)!
  const active=runs.find(r=>r.id===rid),waiting=runs.filter(v=>v.status==='waiting').length
  const busy=runs.some(r=>['queued','running'].includes(r.status))
  useEffect(()=>{if(!busy)return;const t=setInterval(flows.refresh,2500);return()=>clearInterval(t)},[busy,flows.refresh])
  const allowed=tools.filter(t=>specs.data?.tools.includes(t.name))
  function refresh(){specs.refresh();flows.refresh();registry.refresh()}
  return <div>
    <Heading title="标准与工作流" sub="团队共同维护标准。每位负责人单独安排流程并确认写入。">
      <IconBtn title="刷新" icon={RefreshCw} onClick={refresh}/>
      {can(me,"spec.save")&&proof.allowed.every(t=>allowed.some(x=>x.name===t))&&<Btn icon={FileCheck2} onClick={()=>U(proof)}>知识复核模板</Btn>}
      {can(me,"spec.save")&&<Btn tone="primary" icon={Plus} onClick={()=>U({})}>新建标准</Btn>}
    </Heading>
    <Tabs active={tab} choose={T} items={[["specs","团队标准",items.length],["flows","我的流程",work.length],["runs","执行记录",runs.length],["waiting","待复核",waiting]]}/>
    <div className="admin-body">
      <Feedback state={specs}/><Feedback state={flows}/><Feedback state={registry}/>
      {tab==='specs'&&<>
        {specs.data&&!items.length&&<div className="panel"><Empty icon={BookCheck} title="从一份标准开始" hint="写清验收要求，选择允许使用的工具，再编排自己的流程。"
          action={can(me,"spec.save")&&template.allowed.every(t=>allowed.some(x=>x.name===t))?<Btn icon={FileCheck2} onClick={()=>U(template)}>试用项目模板</Btn>:undefined}/></div>}
        <div className="cols-2">{items.map(x=><div className="panel flow-card" key={x.id}>
          <div className="spread"><h3>{x.name}</h3><Status tone="blue">v{x.revision}</Status></div>
          <b>{x.objective}</b><p style={{whiteSpace:"pre-wrap"}}>{x.rules}</p>
          {x.origin&&<a className="link" href={linkTo("kb",{doc:x.origin.doc,part:x.origin.part,offset:x.origin.offset})}>回查知识原文 · {x.origin.label}<ArrowRight size={14}/></a>}
          {!!x.required.length&&<small>必填输入 · {x.required.join('、')}</small>}
          <div className="step-line">{x.allowed.map((n:string)=><code key={n}>{n}</code>)}</div>
          <div className="actions">{can(me,'workflow.save')&&<Btn icon={Workflow} onClick={()=>E({spec:x.id})}>创建流程</Btn>}
            {can(me,'spec.save')&&(me.admin||x.owner===me.id)&&<Btn tone="quiet" icon={PenLine} onClick={()=>U(x)}>修改</Btn>}</div>
        </div>)}</div>
      </>}
      {tab==='flows'&&<>
        {!work.length&&<div className="panel"><Empty icon={Workflow} title="还没有自己的流程" hint="在团队标准中选择一份，设置工具和触发条件。" action={<Btn onClick={()=>T('specs')}>查看标准</Btn>}/></div>}
        <div className="cols-2">{work.map(f=><div key={f.id} className="panel flow-card">
          <div className="spread"><h3>{f.name}</h3><Status tone={f.enabled?'green':''}>{f.trigger_type==='manual'?'手动':(f.enabled?'已开启':'已暂停')}</Status></div>
          <small>遵循 {s(f.spec)?.name} · v{f.spec_rev}　{trigger[f.trigger_type]} {f.trigger_arg}</small>
          <StepStrip steps={f.steps}/>
          {s(f.spec)?.revision!==f.spec_rev&&<p className="warn">标准已更新，请先核对流程。</p>}
          <div className="actions">
            <ComputeAssist feature="workflow" label="检查步骤" source={{id:f.id,version:f.revision}}
              text={()=>[f.name,f.trigger_type,...f.steps.map((step:Obj,i:number)=>
                (i+1)+'. '+step.tool+' · 参数 '+Object.keys(step.args||{}).join('、')+(step.review?' · 人工复核':''))].join('\n')}/>
            {can(me,'workflow.run')&&s(f.spec)&&<Btn tone="primary" icon={Play} disabled={s(f.spec)?.revision!==f.spec_rev} onClick={()=>S(f)}>运行一次</Btn>}
            {can(me,'workflow.save')&&s(f.spec)&&<Btn icon={PenLine} onClick={()=>E(f)}>编辑</Btn>}
          </div>
        </div>)}</div>
      </>}
      {['runs','waiting'].includes(tab)&&<div className="panel">
        {!(tab==='runs'?runs.length:waiting)&&<Empty icon={History} title={tab==='runs'?"还没有执行记录":"没有待复核的步骤"}/>}
        {runs.filter(v=>tab==='runs'||v.status==='waiting').map(v=><button className="flow-entry" key={v.id} onClick={()=>I(v.id)}>
          <div><b>{w(v.workflow)?.name}</b><small>{textDate(v.started,true)}　{trigger[v.reason]} · 已执行 {v.cursor} 步</small></div>
          <span className="row"><Status tone={tone[v.status]}>{status[v.status]}</Status><ChevronRight size={16}/></span>
        </button>)}
      </div>}
    </div>
    {spec&&<EditSpec item={spec} tools={allowed} close={()=>U(undefined)} saved={()=>{U(undefined);T('specs');toast('标准已保存');refresh()}}/>}
    {edit&&s(edit.spec)&&<EditFlow item={edit} spec={s(edit.spec)} registry={tools} close={()=>E(undefined)} saved={()=>{E(undefined);T('flows');toast('流程已保存');refresh()}}/>}
    {start&&<Run flow={start} spec={s(start.spec)} close={()=>S(undefined)} saved={id=>{I(id);S(undefined);T('runs');flows.refresh()}}/>}
    {active&&w(active.workflow)&&s(w(active.workflow).spec)&&<Review r={active} flow={w(active.workflow)} spec={s(w(active.workflow).spec)} close={()=>I('')} done={()=>{I('');T('runs');flows.refresh();toast('复核已记录')}}/>}
  </div>
}
function StepStrip({steps}:{steps:Obj[]}){
  return <div className="step-line">
    {steps.map((s,i)=><React.Fragment key={i}>{!!i&&<ArrowRight size={13}/>}<code className={s.tool==='approve'?'gate':''}>{s.tool==='approve'?'人工复核':s.tool}</code></React.Fragment>)}
  </div>
}
function EditFlow({item,spec,registry,close,saved}:{item:Obj,spec:Obj,registry:Obj[],close:()=>void,saved:()=>void}){
  const {me}=useApp(),a=useAction()
  const [kind,K]=useState<string>(item.trigger_type||'manual')
  const choices=registry.filter(r=>r.loop&&spec.allowed.includes(r.name)&&can(me,r.name))
  const first=choices[0]?.name||'approve'
  const init=item.steps||(spec.origin&&spec.allowed.includes("kb.read")?[{tool:'kb.read',args:{id:spec.origin.doc,part:spec.origin.part,offset:spec.origin.offset,limit:2000}},{tool:'approve',note:'按原文与标准逐条核对本次输入，记录差异与证据。'}]:spec.name===proof.name&&proof.allowed.every(t=>spec.allowed.includes(t))&&spec.required.includes('资料编号')?[{tool:'kb.check',args:{id:'$input.资料编号',min_chars:100,strict:true}},{tool:'approve',note:'核对资料出处、识别质量、用途与授权范围。'}]:isTemplate(spec)?[{tool:'kb.search',args:{q:'$input.项目关键词'}},{tool:'case.list',args:{q:'$input.项目关键词'}},{tool:'approve',note:'逐条打开候选资料，确认来源与适用范围。'}]:[{tool:first}])
  const [steps,S]=useState<Obj[]>(()=>init.map((s:Obj)=>({text:pretty(s.args||{}),note:s.note||'',tool:s.tool})))
  function move(i:number,d:number){const v=[...steps];v.splice(i+d,0,...v.splice(i,1));S(v)}
  function edit(i:number,patch:Obj){S(steps.map((s,n)=>n===i?{...s,...patch}:s))}
  return <Sheet title={item.id?'检查工作流':'创建个人工作流'} subtitle={spec.name+' · v'+spec.revision} wide onClose={close}>
    <form className="stack" onSubmit={e=>{e.preventDefault()
      const f=formVals(e.currentTarget)
      a.run(async()=>call("workflow.save",{name:f.name,spec_id:spec.id,spec_revision:spec.revision,
        steps:steps.map((s,i)=>({note:s.note,tool:s.tool,args:s.tool==='approve'?{}:argsFor(s.text,'第 '+(i+1)+' 步参数')})),
        trigger_type:kind,trigger_arg:f.trigger_arg||'',enabled:kind!=='manual'&&!!f.enabled,id:item.id,revision:item.revision}),saved)
    }}>
      {item.id&&item.spec_rev!==spec.revision&&<p className="warn">引用标准已变更，请按当前版本检查每一步。</p>}
      <div className="flow-spec"><b>{spec.objective}</b><p>{spec.rules}</p><small>必填输入 · {spec.required.join("、")||'无'}</small></div>
      <Field label="流程名称"><input name="name" required maxLength={140} defaultValue={item.name||spec.name}/></Field>
      <div className="cols-2">
        <Field label="何时触发"><select value={kind} onChange={e=>K(e.target.value)}>
          <option value="manual">手动运行</option><option value="daily">每天定时</option><option value="event">本人完成指定操作后</option>
        </select></Field>
        {kind==="daily"&&<Field label="北京时间"><input type="time" name="trigger_arg" defaultValue={item.trigger_arg||"09:00"} required/></Field>}
        {kind==="event"&&<Field label="操作"><select name="trigger_arg" defaultValue={item.trigger_arg} required>
          {registry.filter(t=>t.write&&can(me,t.name)).map(t=><option key={t.name}>{t.name}</option>)}
        </select></Field>}
      </div>
      {kind!=='manual'&&<label className="check"><input type="checkbox" name="enabled" defaultChecked={!!item.enabled}/>保存后启用自动触发</label>}
      <h3>执行步骤 · {steps.length} / 12</h3>
      <small>参数可以引用输入值，如 "$input.项目关键词"，也可引用上一步的输出，如 "$step.1.id"。写入前一步必须是人工复核。</small>
      {steps.map((s,i)=>{
        const t=choices.find(r=>r.name===s.tool)
        return <div key={i} className="stack tight flow-edit">
          <div className="row">
            <b>{i+1}.</b>
            <select aria-label={'第 '+(i+1)+' 步'} value={s.tool} onChange={e=>edit(i,{tool:e.target.value,text:'{}'})}>
              <option value="approve">人工复核</option>
              {s.tool!=='approve'&&!t&&<option value={s.tool} disabled>{s.tool} · 已不可用</option>}
              {choices.map(x=><option key={x.name} value={x.name}>{x.name} · {x.write?'写入':'只读'}</option>)}
            </select>
            <IconBtn title="上移" icon={ArrowUp} disabled={!i} onClick={()=>move(i,-1)}/><IconBtn title="下移" icon={ArrowDown} disabled={i===steps.length-1} onClick={()=>move(i,1)}/>
            <IconBtn title="移除" icon={Trash2} disabled={steps.length===1} onClick={()=>S(steps.filter((_,n)=>n!==i))}/>
          </div>
          {t&&<>
            <small>{t.description}</small>
            <ToolDisclosure key={t.name} name={t.name}/>
            <textarea aria-label="工具参数" value={s.text} rows={Math.min(10,Math.max(2,s.text.split('\n').length))} onChange={e=>edit(i,{text:e.target.value})}/>
          </>}
          <input aria-label="步骤说明" required={s.tool==='approve'} maxLength={500} placeholder={s.tool==='approve'?'填写负责人需要复核的内容':'步骤说明 · 选填'} value={s.note} onChange={e=>edit(i,{note:e.target.value})}/>
        </div>
      })}
      <div className="actions"><Btn icon={Plus} disabled={steps.length>=12} onClick={()=>S([...steps,{tool:first,note:'',text:'{}'}])}>添加工具</Btn>
        <Btn icon={ShieldCheck} disabled={steps.length>=12} onClick={()=>S([...steps,{tool:'approve',note:'',text:'{}'}])}>添加复核</Btn></div>
      <div className="actions end"><Btn onClick={close}>取消</Btn><Btn tone="primary" type="submit" loading={a.busy}>保存流程</Btn></div>
    </form>
  </Sheet>
}
