import {useEffect,useRef,useState} from "react"
import {ArrowLeft,ArrowRight,Check,FilePlus2,GitBranch,LockKeyhole,Plus,Search,Settings2,Trash2} from "lucide-react"
import {Btn,call,can,errText,linkTo,type Obj,Sheet,textDate,useApp,useDebounce,useLoad} from "./lib"
import {co,hostName,hosts,kinds,readSource,roles,short,stamp,type Goal,type Host,type Member,type Page,type Slot,type Source,type Statement,type Task} from "./co"

import CoImport from "./CoImport"
import {MemoryEvidence,MemoryPicker} from "./CoMemory"

const keys:Slot[]=["proposal","demo"]
export function Evidence({items,docs}:{items:Statement[],docs:Obj[]}){
  return <div className="co-evidence">
    {items.map(r=><details key={r.seq} open={r.kind==="correction"}>
      <summary><b>E{r.seq}　{kinds[r.kind]||r.kind}</b> <small>{r.required?"必保":"可选"} · {Array.from(r.text).length.toLocaleString()} 字</small></summary>
      <pre>{r.text}</pre>
    </details>)}
    {docs.map((d,i)=><details key={i}><summary><b>K{i+1}　知识原文</b> <small>第 {d.part} 段 · {short(d.sha)}</small></summary>
      <pre>{d.text}</pre><a className="link" href={linkTo("kb",{doc:d.id,part:d.part})} target="_blank" rel="noreferrer">核对知识库原件</a></details>)}
  </div>
}

export function Changes({items}:{items?:string[]}){
  if(!items?.length)return null
  return <div className="co-notice"><b>相较上一版</b><ul>{items.map(x=><li key={x}>{x}</li>)}</ul></div>
}

function SearchList({tool,base,choose,current,hint}:{tool:string,base?:Obj,choose:(item:Obj)=>void,current?:string,hint:string}){
  const [query,set]=useState(""),[offset,skip]=useState(0)
  const q=useDebounce(query)
  const values={q,limit:8,offset,...base}
  const state=useLoad(()=>call<Page<Obj>>(tool,values),[tool,JSON.stringify(values)])
  const data=state.data
  return <div className="co-pick">
    <label className="co-search"><Search size={16}/><input aria-label={hint} type="search" placeholder={hint} value={query} onChange={e=>{set(e.target.value);skip(0)}}/></label>
    {state.error&&<p role="alert" className="co-error">{state.error}</p>}
    {state.loading?<small>正在读取…</small>:data&&!data.items.length?<small>没有符合条件的记录</small>:
    <div className="co-pick-items">
      {data?.items.map(r=><button key={r.id} type="button" aria-pressed={current===r.id} onClick={()=>choose(r)}>
        <span><b>{r.title||r.name}</b><small>{r.agent?`${r.agent}　·　v${r.version}　·　${r.author}`:r.category||r.owner||"项目"}</small></span>
        {current===r.id?<Check size={16}/>:<Plus size={15}/>}</button>)}
    </div>}
    {data&&data.total>8&&<div className="co-row">
      <button type="button" disabled={!offset} onClick={()=>skip(offset-8)}>上一页</button>
      <small>{offset+1}–{Math.min(offset+8,data.total)} / {data.total}</small>
      <button type="button" disabled={offset+8>=data.total} onClick={()=>skip(offset+8)}>下一页</button></div>}
  </div>
}

type Directory={generation:number,admin:boolean,lead:boolean,enabled:boolean,people:Member[],total:number,lead_id?:string,available:boolean}
async function team(project:string){
  const page=await co<Directory>("directory",{project,limit:100})
  while(page.people.length<page.total){
    const next=await co<Directory>("directory",{project,offset:page.people.length,limit:100})
    if(!next.people.length||next.generation!==page.generation)throw Error("项目授权已更新，请重新打开")
    page.people.push(...next.people)
  }
  return page
}
export function People({people,value,choose,kind,except=[]}:{people:Member[],value:string,choose:(uid:string)=>void,kind:"work"|"review"|"lead",except?:string[]}){
  return <select required={kind!=="lead"} value={value} onChange={e=>choose(e.target.value)}><option value="">选择成员</option>
    {people.filter(u=>u[kind]&&!except.includes(u.id)).map(u=><option key={u.id} value={u.id}>{u.name} · {u.id.slice(-5)}</option>)}
  </select>
}
function Configuration({project,data,reload}:{project:string,data:Directory,reload:()=>void}){
  const {toast}=useApp()
  const [lead,choose]=useState(data.lead_id||"")
  const [enabled,toggle]=useState(true),[checked,confirm]=useState(false),[busy,wait]=useState(false)
  const [error,fail]=useState("")
  async function apply(){
    wait(true);fail("")
    try{
      await co("configure",{project,lead:enabled?lead:data.lead_id,generation:data.generation,enabled,confirmed:checked})
      toast(enabled?"已启用项目协作":"已停止旧授权");reload()
    }catch(e){fail(errText(e))}
    finally{wait(false)}
  }
  if(!data.admin)return null
  return <details className="co-panel" open={!data.enabled}>
    <summary><Settings2 size={16}/> 项目协作设置</summary>
    <div className="co-form">
      <label>指定负责人<People kind="lead" people={data.people} value={lead} choose={v=>{choose(v);confirm(false)}}/></label>
      {data.enabled&&<label className="co-check"><input type="checkbox" checked={!enabled} onChange={e=>{toggle(!e.target.checked);confirm(false)}}/>停用项目协作</label>}
      <label className="co-check"><input type="checkbox" checked={checked} onChange={e=>confirm(e.target.checked)}/>
        {data.enabled?"确认更换负责人或停用会关闭旧委派及未执行的操作。":"确认仅为这个项目开启协作，并授权选定的负责人发起委派。"}</label>
      {error&&<div className="co-error" role="alert">{error}</div>}
      <Btn type="button" tone="primary" onClick={apply} loading={busy} disabled={!checked||busy||!lead}>{data.enabled?"保存项目设置":"启用项目协作"}</Btn>
    </div>
  </details>
}

function initial(task?:Task):Goal{
  const blank:Goal={project:"",source:"",sha:"",version:1,title:"",purpose:"",corrections:[],include:[],knowledge:[],
    proposal:{deliverable:"客户方案",actor:"",host:"Claude Code"},demo:{deliverable:"交互演示",actor:"",host:"Codex"},
    rework:"",validate_first:false,reviewer:"",expires:stamp()+7*86400,budget:120000,parallel:2,files:false,review_export:false,progress:null,required_terms:[]}
  return task?.draft?{...task.draft,rework:"",review_export:false,expires:stamp()+7*86400,task:task.id,previous:task.revision}:blank
}
export default function CoPlan({close,open,project,source,version,memory,task,settings=false}:{
  close:()=>void,open:(id:string)=>void,project?:string,source?:string,version?:number,memory?:Goal["memory"],task?:Task,settings?:boolean}){
  const {me}=useApp()
  const [goal,edit]=useState<Goal>(()=>({...initial(task),memory:memory??task?.draft?.memory,project:task?.project||project||""}))
  const [step,go]=useState(0),[doc,show]=useState<Source>(),[chosen,pick]=useState<Obj>()
  const [active,mark]=useState<{id:string,version?:number}|null>(source?{id:source,version}:task?.draft?{id:task.draft.source}:null)
  const [part,setPart]=useState(1)
  const [terms,setTerms]=useState(goal.required_terms.join("\n"))
  const [preview,setPreview]=useState<Obj>(),[checked,confirm]=useState(false),[busy,wait]=useState(false)
  const [error,fail]=useState(""),[days,setDays]=useState(7)
  const [scope,setScope]=useState("mine")
  const lock=useRef(false)
  const [recording,record]=useState(false)
  const head=useRef<HTMLDivElement>(null)
  const dir=useLoad(()=>team(goal.project),[goal.project],!!goal.project)
  const proj=useLoad(()=>call("project.get",{id:goal.project}),[goal.project],!!goal.project)
  const teamData=dir.error?undefined:dir.data
  const selected=useLoad(()=>readSource(active!.id,active!.version),[active?.id,active?.version],!!active)
  const alter=(update:Partial<Goal>)=>{edit(g=>({...g,...update}));setPreview(undefined);confirm(false);fail("")}
  const next=(n:number)=>{go(n);fail("");confirm(false);head.current?.parentElement?.scrollTo({top:0})}
  useEffect(()=>{
    const d=selected.data
    if(!d||active?.id!==d.id||selected.loading||selected.error||(active.version&&d.version!==active.version))return
    show(d)
    edit(g=>{
      const same=d.sha===g.sha
      const corrections=d.events.filter(e=>e.kind==="correction").map(e=>{
        const old=same&&g.corrections.find(q=>q.by===e.seq)
        return old||{by:e.seq,previous:d.events.slice(0,e.seq-1).reverse().find(x=>x.kind==="user"||x.kind==="correction")?.seq||0,resolution:""}
      })
      return {...g,source:d.id,sha:d.sha,version:d.version,include:same?g.include:[],corrections}
    })
    setPreview(undefined);confirm(false)
  },[active,selected.data,selected.loading,selected.error])
  const updateRole=(slot:Slot,update:Partial<Goal["proposal"]>)=>alter({[slot]:{...goal[slot],...update}})
  const ready=teamData&&!dir.loading&&teamData.lead&&teamData.enabled&&teamData.available
  async function submit(){
    if(settings||lock.current)return
    lock.current=true;wait(true);fail("")
    try{
      if(step===0){
        if(!ready)throw Error("请选择本人负责且已启用的项目")
        if(!doc||doc.id!==goal.source||selected.loading||selected.error)throw Error("请检查所选会话")
        if(goal.memory&&!goal.memory.parts.length)throw Error("请勾选记忆文件段，或移除此册。")
        next(1)
      }else if(step===1){
        const value={...goal,expires:stamp()+days*86400,required_terms:[...new Set(terms.split("\n").map(s=>s.trim()).filter(Boolean))]}
        const result=await co("preview",{goal:value})
        edit(value);setPreview({...result,requestKey:crypto.randomUUID()});next(2)
      }else if(preview&&checked){
        const created=await co("confirm",{goal,proof:preview.proof,confirmed:true},preview.requestKey)
        open(created.id)
      }
    }catch(e){fail(errText(e))}
    finally{wait(false);lock.current=false}
  }
  const people=teamData?.people||[]
  const defaultHead=task?"建立新修订":settings?"项目协作设置":"新建协作"
  return <><Sheet title={defaultHead} subtitle={proj.data?.title||"项目内授权"} onClose={close} noClose={busy} wide modal>
    <form className="co co-form" onSubmit={e=>{e.preventDefault();void submit()}}>
      <div ref={head} className="co-steps">{(settings?["选择项目与负责人"]:["项目与依据","分工与范围","核对并委派"]).map((s,i)=>
        <span key={s} className={i===step?"is-now":""}>{i+1}　{s}</span>)}</div>
      {step===0&&<>
        {!task&&<details className="co-panel" open={!goal.project}>
          <summary>选择所属项目 {proj.data?.title&&" · "+proj.data.title}</summary>
          <SearchList tool="project.list" hint="搜索项目" current={goal.project} choose={v=>alter({project:v.id})}/>
          {can(me,"project.create")&&<a className="link" href={linkTo("project")} target="_blank" rel="noreferrer">到项目中心登记新项目</a>}
        </details>}
        {(dir.error||proj.error)&&<p className="co-error">{dir.error||proj.error}</p>}
        {goal.project&&teamData&&!dir.loading&&<Configuration project={goal.project} data={teamData} reload={dir.refresh} key={goal.project+teamData.generation}/>}
        {teamData&&!dir.loading&&!ready&&<p className="co-notice">{!teamData.available?"协作当前已暂停。":!teamData.admin?"请联系项目创建人或管理员启用协作，并指定你为负责人。":"只有指定的负责人可以委派本项目的任务。"}</p>}
        {!settings&&<>
          <div className="co-row"><h3>选择来源会话</h3>
            {can(me,"collab.capture")&&<Btn type="button" icon={FilePlus2} onClick={()=>record(true)}>录入会话</Btn>}</div>
          <div className="co-pills">{[["mine","我的会话"],["team","团队已发布"]].map(([k,v])=>
            <button key={k} type="button" aria-pressed={scope===k} onClick={()=>setScope(k)}>{v}</button>)}</div>
          <SearchList key={scope} tool="session.list" hint="按会话名称或框架查找" base={{scope}} current={active?.id} choose={s=>{
            show(undefined);mark({id:s.id,version:s.version});fail("")
          }}/>
          {selected.loading&&<small>正在按原顺序读取完整会话…</small>}
          {selected.error&&<p role="alert" className="co-error">{selected.error}</p>}
          {doc&&!selected.loading&&<>
            <div className="co-panel co-form">
              <div className="co-row"><b>{doc.title} · v{doc.version}</b><small>{doc.agent} / {doc.device}</small></div>
              <small>原件 {short(doc.sha)} · {doc.events.length} 条记录 · 用户输入 {doc.events.filter(e=>e.kind==="user"||e.kind==="correction").length} 次 · 可见答复 {doc.events.filter(e=>e.kind==="assistant").length} 次</small>
              <small>必保条目逐字交接，长答复按需勾选。</small>
              {doc.events.map(e=><div className="co-line" key={e.seq}>
                <label className="co-check"><input type="checkbox" checked={e.required||goal.include.includes(e.seq)} disabled={e.required}
                  onChange={v=>alter({include:v.target.checked?[...goal.include,e.seq]:goal.include.filter(i=>i!==e.seq)})}/>
                  E{e.seq} · {kinds[e.kind]||e.kind} <small>{e.required?"必保":"可选"}</small></label>
                <details open={e.kind==="correction"}><summary>{e.text.slice(0,75)}{e.text.length>75?"…":""}</summary><pre>{e.text}</pre></details></div>)}
            </div>
            {goal.corrections.map((cor,i)=><div key={cor.by} className="co-panel co-form">
              <b>E{cor.by} 覆盖哪条原判断？</b>
              <select aria-label={"纠偏 "+cor.by+" 所替代的条目"} required value={cor.previous} onChange={e=>alter({corrections:goal.corrections.map((v,n)=>i===n?{...v,previous:Number(e.target.value)}:v)})}>
                {doc.events.filter(x=>x.required&&x.seq<cor.by).map(x=><option key={x.seq} value={x.seq}>E{x.seq}　{x.text.slice(0,44)}</option>)}</select>
              <label>最终采用的判断<input required maxLength={140} value={cor.resolution} onChange={e=>alter({corrections:goal.corrections.map((v,n)=>i===n?{...v,resolution:e.target.value}:v)})}/></label>
            </div>)}
          </>}
          {["memory.books","memory.index","memory.section","memory.share","memory.preview","context.pending","context.receipt"].every(n=>can(me,n))?
            <MemoryPicker selected={goal.memory} choose={memory=>alter({memory})}/>:goal.memory&&
              <div className="co-panel co-form">
                <p className="co-notice">当前权限不足以核对原记忆册。请先恢复所需权限，或移除引用并重新核对任务依据。</p>
                <Btn type="button" onClick={()=>alter({memory:undefined})}>移除原记忆册</Btn>
              </div>}
          {can(me,"kb.read")&&can(me,"kb.list")&&<details className="co-panel">
            <summary>引用知识段落　{goal.knowledge.length} / 8</summary>
            <SearchList tool="kb.list" hint="搜索案例、课程或方法" choose={r=>{pick(r);setPart(1)}} current={chosen?.id}/>
            {chosen&&<div className="co-row co-space"><b>{chosen.title||chosen.name}</b>
              <label>段号 <input aria-label="知识段号" type="number" min={1} max={500000} value={part} onChange={e=>setPart(Number(e.target.value))}/></label>
              <Btn icon={Plus} disabled={!part||goal.knowledge.length>=8||goal.knowledge.some(d=>d.id===chosen.id&&part===d.part)}
                type="button" onClick={()=>{alter({knowledge:[...goal.knowledge,{id:chosen.id,part}]});pick(undefined)}}>添加此段</Btn></div>}
          </details>}
          {goal.knowledge.map((ref,i)=><div className="co-row" key={i}><small>K{i+1}　{ref.id} · 第 {ref.part} 段</small>
            <Btn icon={Trash2} type="button" onClick={()=>alter({knowledge:goal.knowledge.filter((_,j)=>i!==j)})}>移除</Btn></div>)}
        </>}
      </>}
      {step===1&&<>
        {task&&<div className="co-panel co-form">
          {task.needs_rework&&<p className="co-notice">上轮已退回。请另写可发给执行者和复核人的新要求，原意见留在负责人记录中。</p>}
          <label>本轮对外修订要求{task.needs_rework?"（必填）":"（选填）"}<textarea rows={3} maxLength={1200}
            required={task.needs_rework} value={goal.rework||""} placeholder="例如，补上预约码，并实测空值和过期情况。"
            onChange={e=>alter({rework:e.target.value})}/></label>
        </div>}
        <label>协作名称<input required maxLength={140} value={goal.title} onChange={e=>alter({title:e.target.value})} placeholder="例如，门店方案与演示评审"/></label>
        <label>目标和验收标准<textarea required maxLength={2000} rows={4} value={goal.purpose} onChange={e=>alter({purpose:e.target.value})}
          placeholder="说明要解决的问题、交付范围和验证方法。两项交付共用同一版依据。"/></label>
        <div className="co-row">
          <small>套用分工将按顺序执行、验证，保留已选成员。</small>
          <Btn type="button" onClick={()=>alter({validate_first:true,parallel:1,proposal:{...goal.proposal,host:"DSH",deliverable:"按计划完成的成果"},
            demo:{...goal.demo,host:"manual",deliverable:"验证记录与未解决项"}})}>DSH 执行与验证记录</Btn>
        </div>
        <label className="co-check"><input type="checkbox" checked={!!goal.validate_first}
          onChange={e=>alter({validate_first:e.target.checked,parallel:e.target.checked?1:2})}/>第二项验证第一项的本轮成果</label>
        {goal.validate_first&&<p className="co-notice">第一项提交后才可领取验证。第二项只收到成果编号和摘要，请通过已授权的环境实测。第一项撤回时关联验证也会停止。</p>}
        <small>DSH 可在获准的原生环境实施后手交。本机自动适配只生成文字。Codex 辅助核对，不能代替独立复核人签收。</small>
        <div className="co-grid">
          {keys.map((slot,i)=><div key={slot} className="co-panel co-form">
            <h3><GitBranch size={16}/> 交付 {i+1}</h3>
            <label>交付物 {i+1}<input required maxLength={140} value={goal[slot].deliverable} onChange={e=>updateRole(slot,{deliverable:e.target.value})}/></label>
            <label>执行者 {i+1}<People kind="work" value={goal[slot].actor} people={people} except={[me.id]}
              choose={actor=>{updateRole(slot,{actor});if(goal.reviewer===actor)alter({reviewer:""})}}/></label>
            <label>执行方式 {i+1}<select value={goal[slot].host} onChange={e=>updateRole(slot,{host:e.target.value as Host})}>
              {hosts.map(h=><option key={h} value={h}>{hostName(h)}</option>)}</select></label>
          </div>)}
        </div>
        {goal.proposal.actor&&goal.proposal.actor===goal.demo.actor&&<p className="co-notice">
          {goal.proposal.host===goal.demo.host?"同一成员负责两项工作时，请选择两种不同的执行方式。":"同一成员要分别领取两项工作并提交两份成果。独立复核由另一位成员负责。"}
        </p>}
        <label>独立复核人<People kind="review" people={people} except={[me.id,...keys.map(k=>goal[k].actor)]}
          value={goal.reviewer} choose={reviewer=>alter({reviewer})}/></label>
        <label className="co-check"><input type="checkbox" checked={goal.review_export} onChange={e=>alter({review_export:e.target.checked})}/>
          允许复核人导出本轮文字核对包，供 Codex 等工具辅助检查。含选中原文、知识、两份成果与验证记录，不含附件正文。外发另需授权。</label>
        <label>两份成果都须包含的原文（选填）<textarea rows={2} value={terms} onChange={e=>{setTerms(e.target.value);fail("")}}
          placeholder="例如，最终确认的金额或日期。逐行精确匹配，最多 16 条，不能替代人工核对。"/></label>
        <div className="co-grid">
          <label>授权时长（天）<input type="number" min={1} max={90} required value={days||""} onChange={e=>setDays(Number(e.target.value))}/></label>
          <label>同时执行<select disabled={goal.validate_first} value={goal.parallel} onChange={e=>alter({parallel:Number(e.target.value)})}>
            <option value={2}>允许两项并行</option><option value={1}>每次只允许一项</option></select></label>
          <label>任务总额度<input type="number" min={2048} max={100000000} required value={goal.budget||""} onChange={e=>alter({budget:Number(e.target.value)})}/></label>
          {can(me,"project.progress")&&<label>最终写入进度（选填，%）<input type="number" min={0} max={100} value={goal.progress??""}
            placeholder="留空只归档" onChange={e=>alter({progress:e.target.value===""?null:Number(e.target.value)})}/></label>}
        </div>
        <small>按交接材料的 UTF-8 字节数与预留回复量保守计入额度。外部模型的费用及账户限额由其服务方管理。</small>
        <label className="co-check"><input type="checkbox" checked={goal.files} onChange={e=>alter({files:e.target.checked})}/>
          允许随成果提交私人附件，负责人和复核人可在授权期内按需读取。</label>
      </>}
      {step===2&&preview&&<>
        <div className="co-row"><h3>{goal.title}</h3><small>授权截至 {textDate(goal.expires,true)}</small></div>
        <pre>{goal.purpose}</pre>
        <Changes items={preview.plan.changes}/>
        {preview.plan.goal.rework&&<div className="co-notice">本轮对外修订要求<pre>{preview.plan.goal.rework}</pre></div>}
        {goal.validate_first&&<p className="co-notice">先提交第一项，再凭本轮成果摘要领取和提交第二项验证记录。</p>}
        <div className="co-panel co-form">
          <h3>本轮可读范围</h3>
          <p>负责人 {preview.plan.people.owner.name} 可读所选原文、知识和每份已交付成果。</p>
          <p>复核人 {preview.plan.people.reviewer.name} 可读同一批依据，两项交齐后可读两份成果。{goal.review_export?"本轮允许导出文字核对包。":"未允许导出文字核对包。"}</p>
          <small>两项执行均可领取所选依据。实际收到的条目取决于预检窗口，必保条目和知识不会被删减。执行者只读本人交付的正文。</small>
        </div>
        <div className="co-grid">{keys.map((slot,i)=><div className="co-panel" key={slot}>
          <small>交付 {i+1} · {hostName(goal[slot].host)}</small><h3>{goal[slot].deliverable}</h3>
          <p>{preview.plan.people[slot].name} · 最少 {preview.plan.minimum[slot].toLocaleString()} 单位</p>
          <small>必保 {preview.events.filter((e:Statement)=>e.required).length} 条 · 可选 {preview.events.filter((e:Statement)=>!e.required).length} 条 · 知识 {preview.knowledge.length} 段</small>
        </div>)}</div>
        <div>复核人　<b>{preview.plan.people.reviewer.name}</b>　·　并发 {goal.parallel}　·　总额度 {goal.budget.toLocaleString()}</div>
        <div>附件{goal.files?"已允许":"已关闭"}　·　验收后{goal.progress==null?"只归档":`写入项目进度 ${goal.progress}%`}</div>
        {!!goal.required_terms.length&&<div>逐项匹配　{goal.required_terms.join("　/　")}</div>}
        <div className="co-row"><h3>允许交接的原文</h3><small>v{goal.version} · {short(goal.sha)}</small></div>
        {goal.corrections.map(c=><p className="co-notice" key={c.by}>E{c.by} 取代 E{c.previous}　{c.resolution}</p>)}
        {preview.memory&&<>
          <p>两项工作的执行者和独立复核人都可按需读取以下选段及常驻内容。撤回记忆依据会停止关联委派。
            {goal.review_export&&"文字核对包仅带常驻内容和选段摘要。"}</p>
          <MemoryEvidence index={preview.memory}/>
        </>}
        <Evidence items={preview.events} docs={preview.knowledge}/>
        <p className="co-notice"><LockKeyhole size={16}/> 仅向上列成员开放所选内容。领取后可能留有本机副本，撤回可阻止后续访问和执行。
          {task&&"新修订会关闭旧授权、旧领取及未执行操作，全部成果需要重新提交。"}</p>
        <label className="co-check"><input type="checkbox" checked={checked} onChange={e=>confirm(e.target.checked)}/>
          已核对范围与人员，确认委派</label>
      </>}
      {error&&<p className="co-error" role="alert">{error}</p>}
      <div className="co-end">
        {step>0&&<Btn type="button" icon={ArrowLeft} onClick={()=>next(step-1)} disabled={busy}>上一步</Btn>}
        {settings?<Btn type="button" onClick={close}>关闭</Btn>:<Btn key={step} type="submit" tone="primary" icon={step===2?Check:ArrowRight}
          disabled={busy||(!step&&(!ready||!doc||!!selected.error||selected.loading))||(step===2&&!checked)} loading={busy}>
          {["设置分工","预览交接","确认发起"][step]}</Btn>}
      </div>
    </form>
  </Sheet>
    {recording&&<CoImport close={()=>record(false)} saved={id=>{
      record(false);show(undefined);mark({id});setPreview(undefined);fail("")
      if(id===active?.id&&!active.version)selected.refresh()
    }}/>}
  </>
}
