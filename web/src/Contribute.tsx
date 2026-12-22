import {useState} from 'react'
import {encodeOriginal} from './knowledgeText'
import {Upload,FileText,CloudUpload,ChevronRight,Layers3} from 'lucide-react'
import {Btn,can,call,useApp,useAction,Sheet,Field,Status,bytes,Obj,linkTo,CopyBtn} from './lib'

export const exercises=["理论题","实训题","混合题"]
export const origins=["待核实","实际使用","练习样稿","AI 生成"]
export function Contribute({close,done,exam}:{close:()=>void,done:(id:string)=>void,exam:boolean}){
  const {me,toast}=useApp(),{busy,run}=useAction()
  const [pending,set]=useState<Obj>(),[fields,update]=useState<Obj>({})
  const [scope,S]=useState("private"),[reviewed,R]=useState(false)
  const change=(k:string,v:string)=>{update(m=>({...m,[k]:v,...(k==="category"&&v!=="课程"?{exercise:"",course:"",audience:"",material:"待核实",answers:"待核实",rubric:"待核实"}:{})}));R(false)}
  const choose=(label:string,key:string,values:string[],empty="")=><Field label={label}><select value={fields[key]||""} onChange={e=>change(key,e.target.value)}>
    {empty&&<option value="">{empty}</option>}{values.map(v=><option key={v}>{v}</option>)}</select></Field>
  const input=(label:string,key:string,hint:string,required=false)=><Field label={label}><input value={fields[key]||""} required={required}
    maxLength={["source","title","version"].includes(key)?140:100} onChange={e=>change(key,e.target.value)} placeholder={hint}/></Field>
  function pick(file?:File){
    if(!file||busy)return
    if(!file.size||file.size>16*1024*1024){toast("请选择 16 MiB 以内的非空文件","err");return}
    run(async()=>call('kb.prepare',{filename:file.name,data_base64:await encodeOriginal(file)}),p=>{
      set(p);S("private");R(false)
      update({...p.suggested,...(exam?{category:"课程",exercise:p.suggested.exercise||""}:{})})
    })
  }
  const discard=()=>{if(!pending||!can(me,"kb.withdraw")){close();return}
    run(()=>call('kb.withdraw',{id:pending.upload_id,confirm:true}),()=>set(undefined))}
  function submit(){
    if(!pending||!reviewed||busy)return
    if(exam&&!fields.exercise){toast("请选择理论题、实训题或混合题","err");return}
    run(()=>call('kb.submit',{upload_id:pending.upload_id,details:fields,scope,confirm:true,confirm_team:scope==="team"}),
      r=>{toast(r.reused?"已定位到同一份资料":scope==="team"?"已录入团队知识库":"已保存为私人资料");done(r.id)})
  }
  return <Sheet title="提交知识资料" subtitle="知识库 · 核对后入库" wide onClose={()=>{if(!busy)close()}}>
    {!pending?<div className="stack">
      <label className="kb-choose" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();pick(e.dataTransfer.files[0])}}>
        <CloudUpload size={32}/><strong>{busy?"正在提取正文…":"选择文件或拖入此处"}</strong>
        <span>PDF、Word、Excel、PPT、图片、Markdown、TXT、CSV</span>
        <small>单份文件上限 16 MiB，Office 请使用新版格式。</small>
        <input type="file" disabled={busy} aria-label="选择知识文件" accept=".md,.txt,.csv,.docx,.pptx,.xlsx,.pdf,.png,.jpg,.jpeg" onChange={e=>{pick(e.target.files?.[0]);e.target.value=""}}/>
      </label>
      <p className="note">先提取文字供你核对。未确认的文件仅本人可见，暂存 24 小时。私人会话中的附件不会自动进入这里。</p>
      <CopyBtn label="复制给 Agent 的入库指令" text="请通过 EDone MCP 仅处理我选定的这一份文件，用 kb.prepare 提交原件和实际设备、智能体框架。展示标题、来源、版本、同内容资料及可见范围，缺项请询问。经我确认后才能调用 kb.submit，默认仅自己可见。若未明确允许，不得向团队公开或转为案例。完成后用 kb.read 核对原文，返回引用链接。"/>
    </div>:<form className="stack" onSubmit={e=>{e.preventDefault();submit()}}>
      <div className="spread wrap"><div className="row"><FileText size={18}/><b className="kb-long">{pending.filename}</b></div><Btn disabled={busy} tone="quiet" onClick={discard}>{can(me,"kb.withdraw")?"放弃并重新选择":"返回"}</Btn></div>
      <small>{bytes(pending.size)}　·　{pending.chars} 字　·　提交人 {pending.teacher}</small>
      {pending.same_count>0&&<details className="note"><summary>已发现 {pending.same_count} 条相同内容，可核对来源再决定</summary>{pending.same.map((r:Obj)=><div key={r.id}>{r.name} · {r.teacher} · {r.path}</div>)}</details>}
      {pending.excerpt?<details className="note" open><summary>提取预览</summary><p className="kb-long">{pending.excerpt}</p></details>:<p className="warn">未识别到文字，请补入资料说明，原件仍可下载。</p>}
      <div className="contrib-grid">
        {input("标题","title","让同事能找到这份资料",true)}
        {exam?<Field label="分类"><input value="课程" readOnly/></Field>:choose("分类","category",["课程","案例","方法论"])}
        {input("出处","source","原作者、项目或授权来源",true)}
        {input("版本","version","例如 2026 年交付版",true)}
        {input("项目（选填）","project","所属项目")}
        {choose("复用许可","license",["待核实","仅供查阅","允许团队复用"])}
        <small className="note">选择「允许团队复用」并提交到团队后，成员才可转为案例、标准或排期。独立对外分享需另行授权。</small>
        {fields.category==="课程"&&<>
          {choose("课程资料类型","exercise",exercises,exam?"请选择题型":"一般课程资料")}
          {input("课程名称","course","例如 运营实战",!!fields.exercise)}
          {fields.exercise&&<>
            {input("适用对象","audience","例如 业务主管",true)}
            {choose("题目来源","material",origins)}
            {choose("参考答案","answers",["待核实","含答案","无答案","另存"])}
            {choose("评分依据","rubric",["待核实","含评分标准","无评分标准","另存"])}
          </>}
        </>}
      </div>
      {fields.exercise&&<small className="note">实际用过的题请标明使用场次，生成或模拟题请如实标记。答案、评分依据与复用许可可先留作待核实。</small>}
      <Field label="资料说明"><textarea rows={3} value={fields.description||""} required={!pending.sections} onChange={e=>change("description",e.target.value)} placeholder="可写关键词、适用条件或另存的答案位置，不要填写密码或临时链接" maxLength={4000}/></Field>
      <Field label="可见范围"><select value={scope} onChange={e=>{S(e.target.value);R(false)}}><option value="private">仅自己可见</option><option value="team">团队成员可按权限查阅和下载</option></select></Field>
      <label className="kb-consent"><input type="checkbox" required checked={reviewed} onChange={e=>R(e.target.checked)}/>{scope==="private"?"已核对内容和出处，保存至我的知识库":"已核对原件和授权，允许团队查看内容并按权限下载"}</label>
      <div className="actions"><Btn tone="primary" type="submit" icon={Upload} disabled={!reviewed} loading={busy}>{scope==="private"?"保存私人资料":"确认团队入库"}</Btn><small>不会向外部访客发布</small></div>
    </form>}
  </Sheet>
}

export function Sources({row:r,close}:{row:Obj,close:()=>void}){
  const {me,toast}=useApp(),{busy,run}=useAction()
  const [confirm,set]=useState(false)
  const m=r.details
  return <>
    {m&&<div className="kb-evidence">
      <div className="actions"><Status tone={r.scope==="private"?"amber":"blue"}>{r.scope==="private"?"仅自己":"团队资料"}</Status>
        <b>{r.scope==="private"?r.device:r.teacher} · {r.agent}</b><span>{m.version}</span><span>{m.license}</span></div>
      <div>出处　{m.source}{m.project&&"　·　"+m.project}</div>
      {m.description&&<p>{m.description}</p>}
      {m.exercise&&<div>课程　{[m.course,m.exercise,m.audience,m.material,m.answers,m.rubric].join(" · ")}</div>}
      {r.owner_view&&can(me,'kb.withdraw')&&(confirm?<div className="stack">
        <p className="warn">撤回将停止检索、原件下载和来源引用。已引用该资料的案例可能失效，另存的副本不受影响。</p>
        <div className="actions"><Btn tone="danger" loading={busy} onClick={()=>run(()=>call("kb.withdraw",{id:r.id,confirm:true}),()=>{toast("已撤回资料");close()})}>确认撤回</Btn><Btn onClick={()=>set(false)}>取消</Btn></div></div>:<Btn tone="quiet" onClick={()=>set(true)}>撤回资料</Btn>)}
    </div>}
    {can(me,"kb.list")&&r.sources?.length>1&&<details className="kb-evidence">
      <summary><Layers3 size={14}/> 相同内容的 {r.sources.length} 条出处</summary>
      {r.sources.map((s:Obj)=><a key={s.id} className="kb-ref" href={linkTo("kb",{doc:s.id})}><div><b>{s.name}{s.id===r.id?" · 当前":""}</b><small>{s.teacher}　{ s.path }</small></div><ChevronRight size={15}/></a>)}
    </details>}
  </>
}
