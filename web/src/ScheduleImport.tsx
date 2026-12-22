import {useState} from "react"
import {ArrowLeft,CalendarCheck,ClipboardList,FileSpreadsheet,Pencil} from "lucide-react"
import {Btn,call,can,CopyBtn,Empty,Feedback,Field,Obj,Pager,SearchBox,Sheet,Status,Tabs,useApp,useDebounce,useTool} from "./lib"
import {encodeOriginal} from "./knowledgeText"

const labels:Record<string,string>={add:'新增',change:'调整',cancel:'取消',bind:'关联标识',unchanged:'无变化'}
function time(x:Obj){return [x.start||'缺日期',x.end].filter(Boolean).join(' 至 ').replaceAll('T',' ')}
function summary(r:Obj){
  return [r.title||'缺少任务',r.phase,r.person||'缺负责人',time(r),r.kind==='milestone'?'里程碑':'日程'].filter(Boolean).join(' · ')
}
function InputSource({id,set}:{id:string,set:(id:string)=>void}){
  const [q,Q]=useState(''),[offset,O]=useState(0),[format,F]=useState('xlsx')
  const state=useTool('kb.list',{format,q:useDebounce(q),limit:6,offset,grouped:false},!id)
  const doc=useTool('kb.read',{id,limit:200},!!id)
  if(id)return <div className="spread wrap">
    <span className="note">已选　{doc.data?.name||doc.error||'核对来源中'}{doc.data?.format&&' · '+doc.data.format.toUpperCase()}</span>
    <Btn onClick={()=>set('')}>改选资料</Btn>
  </div>
  return <div className="stack tight">
    <div className="actions">
      <SearchBox value={q} onChange={v=>{Q(v);O(0)}} placeholder="查找团队执行清单"/>
      <select aria-label="清单格式" value={format} onChange={e=>{F(e.target.value);O(0)}}>{['xlsx','csv','tsv','md','txt','ics'].map(f=><option key={f} value={f}>{f.toUpperCase()}</option>)}</select>
    </div>
    <Feedback state={state} empty={!state.data?.total}><small>未找到这个格式的资料</small></Feedback>
    {state.data?.items.map((v:Obj)=><button key={v.id} type="button" className="plan-option" disabled={!!v.restricted||v.reusable===false} onClick={()=>set(v.id)}>{v.name}{v.restricted?' · 受限':v.reusable===false?' · 复用待确认':''}</button>)}
    <Pager offset={offset} limit={6} onPage={O} total={state.data?.total||0}/>
  </div>
}
function Editing({value:x,set,project}:{value:Obj,set:(v:Obj)=>void,project:Obj}){
  const options=project.items.filter((i:Obj)=>['event','milestone'].includes(i.kind))
  function update(k:string,v:string){set({...x,[k]:v})}
  return <div className="plan-input">
    {([['title','任务',140],['phase','阶段',100],['person','负责人',100],['ref','任务标识（可选）',240],['start','开始日期或时间',16],['end','结束日期或时间',16]] as const).map(([k,label,max])=>
      <Field key={k} label={label}><input maxLength={max} placeholder={['start','end'].includes(k)?'YYYY-MM-DD 或 YYYY-MM-DDTHH:mm':''} value={x[k]||''} onChange={e=>update(k,e.target.value)}/></Field>)}
    <Field label="类型"><select value={x.kind||''} onChange={e=>update('kind',e.target.value)}>
      <option value="">保留原类型，新增默认日程</option><option value="event">日程</option><option value="milestone">里程碑</option>
    </select></Field>
    <Field label="操作"><select value={x.operation} onChange={e=>update('operation',e.target.value)}>
      <option value="auto">自动比对</option><option value="add">新增</option><option value="change">调整</option><option value="cancel">取消</option>
    </select></Field>
    <Field label="匹配已有安排"><select value={x.item||''} onChange={e=>update('item',e.target.value)}><option value="">按标识或任务名比对</option>
      {options.map((r:Obj)=><option value={r.id} key={r.id}>{r.title} · {r.person} · {r.start}</option>)}
    </select></Field>
    {x.warning&&<label className="plan-check"><input type="checkbox" onChange={()=>update('warning','')}/>我已修正并核对　{x.warning}</label>}
  </div>
}
export function ScheduleImport({project:p,source='',close,saved}:{project:Obj,source?:string,close:()=>void,saved:()=>void}){
  const {me}=useApp()
  const [mode,M]=useState(source?'kb':'table'),[doc,D]=useState(source),[year,Y]=useState(''),[text,V]=useState(''),[file,F]=useState<File>()
  const [error,E]=useState(''),[busy,B]=useState(false),[tasks,T]=useState<Obj[]>([]),[checked,C]=useState<number[]>([])
  const [input,I]=useState<Obj>(),[plan,P]=useState<Obj>(),[ack,A]=useState(false),[confirmed,H]=useState(false),[result,R]=useState<Obj>()
  const [edit,X]=useState(-1),[filter,K]=useState('all')
  const [sheets,L]=useState<string[]>([]),[sheet,S]=useState('')
  const allowed=can(me,'project.apply')
  const canKb=can(me,'kb.read')&&can(me,'kb.download')
  const needs=plan?.items.some((r:Obj)=>checked.includes(r.line)&&(r.warnings.length||r.conflict_count))
  function reset(){C([]);A(false);H(false);P(undefined);R(undefined);E('')}
  function changeMode(v:string){M(v);F(undefined);L([]);S('');reset()}
  function exit(){if(!busy&&(result||!tasks.length||window.confirm('放弃本次预演？尚未确认的安排不会写入项目。')))result?saved():close()}
  function toggle(n:number){C(checked.includes(n)?checked.filter(k=>k!==n):[...checked,n]);H(false);A(false)}
  async function preview(extract:boolean){
    if(busy)return
    B(true);E('');reset()
    try{
      let rows=tasks,params=input
      if(extract){
        if(mode==='local'&&(!file?.size||file.size>8*1024**2))throw new Error('请选择一份非空且不超过 8 MiB 的清单。')
        const args=mode==='local'&&file?{filename:file.name,data_base64:await encodeOriginal(file)}:mode==='kb'?{document:doc}:{text}
        const v=await call('project.extract',{project_id:p.id,...args,year:year?Number(year):null,sheet})
        rows=v.tasks;T(rows)
        params={project_id:p.id,...(v.document?{document:v.document,source_sha:v.source_sha}:{})}
        I(params);L(v.sheets||[]);S(v.sheet||'')
      }
      const v=await call('project.plan',{...params,tasks:rows})
      P(v);X(-1);K('all')
    }catch(e){E(e instanceof Error?e.message:'未能预演，请检查文件或稍后重试。')}
    finally{B(false)}
  }
  async function apply(){
    if(busy||!checked.length||!plan||!confirmed)return
    B(true);E('')
    try{
      const r=await call("project.apply",{...input,tasks,revision:plan.revision,fingerprint:plan.fingerprint,selected:checked,confirm:confirmed,acknowledge:ack})
      R(r)
    }catch(e){E(e instanceof Error?e.message:'写入未完成，请重新预演。');H(false)}
    finally{B(false)}
  }
  const issues=plan?.items.filter((r:Obj)=>r.errors.length||r.warnings.length||r.conflict_count).length||0
  const items=plan?.items.filter((r:Obj)=>filter==='all'||(filter==='chosen'?checked.includes(r.line):filter==='issue'?r.errors.length||r.warnings.length||r.conflict_count:r.selectable))||[]
  const alert=error&&<p className="warn" role="alert">{error}</p>
  const changing=edit>=0
  return <Sheet title={result?'已写入选中的安排':plan?'逐项核对排期':'从执行清单生成排期'} subtitle={p.title} wide noClose={busy} onClose={exit}
    footer={result?<Btn tone="primary" onClick={saved}>回到项目</Btn>:plan?<div className="plan-footer">
      <Btn icon={ArrowLeft} disabled={busy} onClick={()=>{if(changing&&!confirm('重新解析会覆盖本次编辑，确认返回？'))return;reset();T([]);X(-1)}}>更换清单</Btn>
      <Btn icon={ClipboardList} loading={busy} onClick={()=>preview(false)}>重新比对</Btn>
      {allowed&&<Btn icon={CalendarCheck} tone="primary" loading={busy} disabled={!confirmed||!checked.length||changing||needs&&!ack} onClick={apply}>确认写入 {checked.length} 项</Btn>}
    </div>:<Btn tone="primary" icon={FileSpreadsheet} loading={busy} disabled={mode==='table'?!text.trim():mode==='local'?!file:!doc} onClick={()=>preview(true)}>提取并预演</Btn>}>
    {result?<div className="stack">
      <p className="note">共确认 {result.total} 项，当前项目版本 v{result.revision}。取消项保留在变更记录中。</p>
      {result.items.map((v:Obj)=><div key={v.line}>{labels[v.action]}　{tasks[v.line-1].title}</div>)}
    </div>:!plan?<div className="stack">
      <p>只提取你选定的一份清单。预演不修改项目，所有时间按北京时间核对。</p>
      <Tabs items={canKb?[['table','粘贴表格'],['local','本地文件'],['kb','知识库']]:[['table','粘贴表格'],['local','本地文件']]} active={mode} choose={changeMode}/>
      {mode==='table'?<Field label="复制 Excel 表格或粘贴 CSV"><textarea aria-label="执行清单内容" rows={7} maxLength={250000} placeholder={'阶段,日期,时间,具体任务/动作,责任人,操作\n筹备,YYYY-MM-DD,09:00-10:00,核对方案,顾问甲,新增'} value={text} onChange={e=>V(e.target.value)}/></Field>:mode==='local'?
        <Field label="选择清单" hint="支持 XLSX、CSV、TSV、Markdown 表格、TXT、ICS，8 MiB 以内。只使用提取内容，不保存本地原件。">
          <input type="file" accept=".xlsx,.csv,.tsv,.txt,.md,.ics" onChange={e=>{F(e.target.files?.[0]);L([]);S('')}}/>
        </Field>:<InputSource id={doc} set={v=>{D(v);L([]);S('')}}/>}
      <Field label="未写年份时采用" hint="填写前请核对资料年份。跨年安排须分别写完整日期。"><input type="number" min={1900} max={2200} value={year} onChange={e=>Y(e.target.value)} placeholder="留空时逐行核对"/></Field>
      {sheets.length>1&&<Field label="工作表"><select value={sheet} onChange={e=>S(e.target.value)}>{sheets.map(v=><option key={v}>{v}</option>)}</select></Field>}
      <details className="disclosure"><summary>表头、时间与日历支持范围</summary>
        <div className="stack tight"><p>每批最多 200 条。支持阶段、任务、负责人、开始、结束、类型、操作、任务标识。日期可另配时间列。操作留空时按标识或名称比对。缺席本次清单的事项保持原样。</p>
        <CopyBtn label="复制表头" text={'阶段\t任务\t负责人\t开始\t结束\t类型\t操作\t任务标识'}/>
        <p>ICS 只读取单次日程，UTC 换算为北京时间。没有时区的日程按北京时间处理。请补齐负责人。暂不读取订阅链接或重复规则，也不会回写外部日历。</p></div>
      </details>
      {alert}
    </div>:<div className="stack">
      <p className="note">{sheet?sheet+' · ':''}读取 {plan.total} 项，{plan.eligible} 项可选。项目 v{plan.revision}。{sheets.length>1?'还有其他工作表，可返回选择。':''}未勾选的项目将保留原状。</p>
      <Tabs compact active={filter} choose={K} items={[['all','全部',plan.total],['issue','需留意',issues],['eligible','可写入',plan.eligible],['chosen','已勾选',checked.length]]}/>
      {changing&&<strong className="warn">正在编辑第 {edit+1} 项。请修改后重新比对，再选择要写入的安排。</strong>}
      {!items.length&&<Empty title="此筛选下没有安排"/>}
      {items.map((r:Obj)=>{
        const i=r.line-1
        return <section className="preview-task stack tight" key={r.line}>
          <div className="spread wrap"><label className="plan-check">
            <input type="checkbox" checked={checked.includes(r.line)} disabled={busy||!allowed||!r.selectable||changing} onChange={()=>toggle(r.line)}/>
            <b>第 {r.line} 项</b><Status tone={r.errors.length?'amber':r.action==='cancel'?'violet':'blue'}>{labels[r.action]}</Status>
            <small>{r.position}{r.action==='bind'&&` · 任务标识 ${tasks[r.line-1].ref}`}</small>
          </label><Btn icon={Pencil} disabled={busy||changing&&i!==edit} onClick={()=>{X(i);C([]);A(false);H(false);K('all')}}>修正本项</Btn></div>
          {r.old&&<small>原记录　{summary(r.old)} · 第 {r.old.revision} 版</small>}
          <p>{summary(r.proposed)}</p>
          {r.errors.length>0&&<small className="plan-blocked">{r.errors.join('、')}</small>}
          {r.warnings.length>0&&<small className="plan-warning">{r.warnings.join('、')}</small>}
          {r.conflict_count>0&&<div className="warn">负责人时间重叠 {r.conflict_count} 处
            {r.conflicts.map((x:Obj,j:number)=><p key={j}>{x.line?'清单第 '+x.line+' 项':x.project} · {x.title} · {time(x)}</p>)}{r.conflict_count>5&&<small>仅列前五项，请核对公共日历。</small>}
          </div>}
          {i===edit&&<><Editing project={p} value={tasks[i]} set={v=>T(tasks.map((x,j)=>i===j?v:x))}/><Btn tone="soft" loading={busy} onClick={()=>preview(false)}>修正并重新比对</Btn></>}
        </section>
      })}
      {needs&&<label className="plan-check"><input type="checkbox" checked={ack} onChange={e=>A(e.target.checked)}/>我已逐项核实所选提示、负责人及时间冲突。</label>}
      {checked.length>0&&<label className="plan-check"><input type="checkbox" checked={confirmed} onChange={e=>H(e.target.checked)}/>我确认选中项目准确并允许团队查看，取消的安排将从公共日历撤下。</label>}
      {alert}
    </div>}
  </Sheet>
}
