import {useState} from 'react'
import {ArrowUpRight, BookOpen, ChevronRight, CircleHelp, Cpu, KeyRound, MessageSquareText, Play, Plus, RefreshCw, Send, ShieldCheck, Terminal} from 'lucide-react'
import {api, errText, Btn, changeParams, CopyBtn, Feedback, Field, fmt, Heading, IconBtn, linkTo, param, Sheet, Status, Tabs, useAction, useApp, useLoad} from './lib'
import {appIDs, apps, Dialog, Entry, KeyList, Meters, ModelChoices, Note, Personal, Team, Trends} from './ComputeShared'
import Administration from './ComputeAdmin'
import {CalculatorButton} from './ComputePrice'
import './compute.css'

function PlayModel({model,close,refresh}:Dialog & {model:Entry}){
  const [error,fail]=useState('')
  const [question,set]=useState(''),[reply,answer]=useState('')
  const {run,busy}=useAction()
  return <Sheet title="试用模型" subtitle={model.title+' · '+model.id} noClose={busy} onClose={close} modal
    footer={<><Btn disabled={busy} onClick={close}>关闭</Btn>
      <Btn type="submit" tone="primary" form="cc-play" disabled={!question.trim()} loading={busy} icon={Send}>发送</Btn></>}>
    <form id="cc-play" className="stack" onSubmit={e=>{
      e.preventDefault()
      if(!question.trim()||busy)return
      answer('');fail('')
      run(async()=>{
        try{
          const data=await api('/compute/play',{model:model.id,text:question})
          const content=data.choices?.[0]?.message?.content
          answer(typeof content==='string'&&content?content:'模型未返回可显示的文本，请查看调用详情。')
        }catch(e){fail(errText(e))}finally{refresh()}
      })
    }}>
      <Note>按模型实际用量占用人民币预算。内容将发给团队配置的模型服务商，请勿提交学生隐私、密钥或机密资料。</Note>
      <Field label="单次提问" hint={question.length+' / 4000 字 · 每次独立发送，不携带上一次内容'}>
        <textarea autoFocus required rows={5} maxLength={4000} disabled={busy} value={question} onChange={e=>set(e.target.value)} placeholder="例如，给出两个适合课堂讨论的开放式问题。"/>
      </Field>
      {error&&<div role="alert"><Note warn>{error}</Note></div>}
      <div role="status">{busy?'模型正在生成回复…':reply&&<div className="cc-reply"><strong>模型回复</strong><p>{reply}</p><CopyBtn text={reply} label="复制回复"/></div>}</div>
    </form>
  </Sheet>
}

function IssueKey({models,close,refresh}:Dialog & {models:Entry[]}){
  const [selected,set]=useState<string[]>(models.length===1?[models[0].id]:[])
  const [label,name]=useState(''),[days,expiry]=useState(30),[secret,issued]=useState('')
  const {run,busy}=useAction()
  if(secret)return <Sheet title="个人密钥已创建" subtitle={label} modal onClose={close} noClose
    footer={<Btn tone="primary" onClick={close}>已保存，关闭</Btn>}>
    <div className="stack">
      <Note warn>完整密钥只显示这一次。请保存在本机的密码管理器，避免发给他人或粘贴到对话中。</Note>
      <code className="cc-secret" dir="ltr">{secret}</code>
      <div className="row"><CopyBtn text={secret} label="复制密钥"/><small>{days} 天有效 · {selected.length} 个模型</small></div>
    </div>
  </Sheet>
  return <Sheet title="创建个人密钥" subtitle="个人工具" onClose={close} noClose={busy} modal
    footer={<><Btn onClick={close} disabled={busy}>取消</Btn><Btn form="cc-issue" type="submit" tone="primary" loading={busy}
      disabled={!selected.length||!label.trim()}>创建密钥</Btn></>}>
    <form id="cc-issue" className="stack" autoComplete="off" onSubmit={e=>{
      e.preventDefault()
      if(selected.length&&label.trim())run(()=>api('/compute/keys',{label:label.trim(),models:selected,days}),d=>issued(d.secret))
    }}>
      <Field label="名称"><input value={label} maxLength={50} required onChange={e=>name(e.target.value)} autoFocus placeholder="如，办公室电脑上的编辑器"/></Field>
      <Field label="有效期"><select value={days} onChange={e=>expiry(Number(e.target.value))}>
        {[1,7,30,90,180,365].map(d=><option key={d} value={d}>{d} 天</option>)}</select></Field>
      <div className="stack tight"><strong>授权模型 · 已选 {selected.length}</strong>
        <ModelChoices items={models} chosen={selected} set={set}/></div>
      <Note>只选当前工具需要的模型。所有个人密钥、站内应用和课堂调用共享你的个人额度。</Note>
    </form>
  </Sheet>
}

function Access({data,refresh}:{data:Personal,refresh:()=>void}){
  const [issue,open]=useState(false)
  const [snippet,select]=useState('chat')
  const types={chat:'Chat Completions',responses:'Responses',messages:'Messages'}
  const models=data.models.client
  const [model,choose]=useState('')
  const chosen=models.some(m=>m.id===model)?model:models[0]?.id
  const path=snippet==='chat'?'chat/completions':snippet
  const request=JSON.stringify({model:chosen,...(snippet==='responses'?{input:'你好'}:{messages:[{role:'user',content:'你好'}]}),
    ...(snippet==='messages'?{max_tokens:Math.min(512,models.find(m=>m.id===chosen)?.max_output||512)}:{})},null,2)
  const auth=snippet==='messages'?'  -H "x-api-key: $EDONE_API_KEY" \\\n  -H "anthropic-version: 2023-06-01"':'  -H "Authorization: Bearer $EDONE_API_KEY"'
  const code='curl "'+data.base_url+'/'+path+'" \\\n'+auth+' \\\n  -H "Content-Type: application/json" \\\n  -d \''+request+'\''
  return <div className="stack">
    <section className="panel padded stack">
      <div className="spread wrap"><h2>接入个人工具</h2>
        <Btn tone="primary" icon={Plus} disabled={!models.length} onClick={()=>open(true)}>创建个人密钥</Btn></div>
      {models.length?<><div className="cc-url"><div><small>API 基础地址（Base URL）</small><code>{data.base_url}</code></div>
        <CopyBtn text={data.base_url} label="复制地址"/></div>
        <p className="soft-text">在客户端填入基础地址、个人密钥和下方模型 ID。每个设备建议单独建一把密钥，便于撤销。</p>
        <details className="cc-example"><summary><Terminal size={16}/>查看调用示例</summary>
          <div className="stack">
            <div className="cols-2">
              <Field label="模型"><select value={chosen} onChange={e=>choose(e.target.value)}>
                {models.map(m=><option key={m.id}>{m.id}</option>)}</select></Field>
              <Field label="接口"><select value={snippet} onChange={e=>select(e.target.value)}>
                {Object.entries(types).map(([key,name])=><option key={key} value={key}>{name}</option>)}</select></Field>
            </div>
            <div className="cc-code"><pre>{code}</pre><CopyBtn text={code} label="复制示例"/></div>
            <small>示例适用 Bash。先安全设置本机环境变量 EDONE_API_KEY。支持情况取决于模型通道，目前仅开放文本和本地函数工具。</small>
          </div>
        </details></>:<Note warn>{data.blocked.client}。如需接入，请联系管理员分配个人工具权限及模型。</Note>}
    </section>
    <KeyList items={data.keys} refresh={refresh}/>
    {issue&&<IssueKey models={models} close={()=>{open(false);refresh()}} refresh={refresh}/>}
  </div>
}

const icons={center:MessageSquareText,client:Terminal,courses:BookOpen}
function Available({data,go,play}:{data:Personal,go:(v:string)=>void,play:(m:Entry)=>void}){
  const entries=Array.from(new Map(appIDs.flatMap(a=>data.models[a]).map(m=>[m.id,m])).values())
  const options=entries.filter(m=>m.price).map(m=>({id:m.id,title:m.title+' · '+m.id,book:m.price!}))
  return <section className="panel cc-access">
    <header className="panel-head"><h2>我的模型</h2><CalculatorButton items={options} peak={data.peak}/></header>
    <div className={appIDs.every(a=>data.models[a].length<=2)?'cc-tool-grid':''}>{appIDs.map(a=>{
      const Icon=icons[a],items=data.models[a]
      return <div key={a} className="cc-tool">
        <div className="spread"><div className="inline"><Icon size={16}/><strong>{apps[a]}</strong></div>
          {!!items.length&&(a==='client'?<button className="link" onClick={()=>go('keys')}>连接工具 <ChevronRight size={14}/></button>:
            a==='courses'?<a className="link" href={linkTo('courses')}>打开课堂 <ArrowUpRight size={14}/></a>:<small>{fmt(items.length)} 个模型</small>)}
        </div>
        {!items.length?<small>{data.blocked[a]}</small>:
          <div className="cc-models">{items.map(m=><div key={m.id} className="cc-model">
            <span className="cc-name"><strong>{m.title}</strong><small>{data.providers[m.provider]} · {m.id}</small></span>
            {a==='center'?<Btn tone="soft" className="sm" icon={Play} onClick={()=>play(m)}>试用</Btn>:
              a==='client'?<CopyBtn className="sm" text={m.id} label="复制 ID"/>:<Status tone="green">课堂指定</Status>}
          </div>)}</div>}
      </div>
    })}</div>
  </section>
}

function Guide({admin,close}:{admin:boolean,close:()=>void}){
  return <Sheet title="算力中心使用说明" onClose={close}>
    <div className="stack guide">
      <a className="link" href="/compute/flows#compute" target="_blank" rel="noopener">查看算力中心协作流程图 <ArrowUpRight size={15}/></a>
      <section><h3>从哪里开始</h3><p>使用现有钉钉账号进入工作台。开通后可在「我的算力」试用文本模型，或在「个人密钥」连接自己的工具。教师使用已接入的课堂功能无需粘贴密钥。</p></section>
      <section><h3>知识库和上下文如何使用</h3><p>站内应用包括网页试用、素材清洗、听记、上下文识别和其他页面的算力助手。先核对发送片段与预留金额，再点「确认发送」。本地提取、手动整理和查看结果不占算力。</p></section>
      <section><h3>为什么还有余量却不能调用</h3><p>每次调用同时检查团队、当前工具和个人的授权与限额。同一笔用量只记录一次，任意一层达到上限都会暂停新请求。个人页面仅展示本人的用量。按北京时间每日零点、每周一和每月一日重置对应额度。</p></section>
      <section><h3>用量如何计算</h3><p>以人民币设置预算，按模型的普通输入、缓存读写和输出分别核算。DeepSeek 依据发起时的北京时间区分空闲和高峰。发出前预留，收到完整用量后返还差额。明确失败会释放预留，中断且缺少用量时保留估算。员工无需充值。</p></section>
      <section><h3>哪些信息会被记录</h3><p>管理员可查看使用人、工具、模型、时间、状态与用量。算力台账不存提问与回答，模型服务商和业务工具有各自的数据处理规则。密钥若泄露，请立即撤销。</p></section>
      {admin&&<section><h3>管理员开通顺序</h3><p>在「模型与通道」添加模型，可填写服务商的 API 地址和密钥直连，或选择已有的 Sub2API 通道。核对人民币单价后，在「团队管理」设置全团队和工具限额，再向指定成员开放模型与工具。课堂还需要单独配置统一入口。</p></section>}
    </div>
  </Sheet>
}

export default function Compute(){
  const {me}=useApp()
  const items:[string,string][]=[['mine','我的算力'],['keys','个人密钥']]
  if(me.admin)items.push(['team','团队管理'],['models','模型与通道'])
  const [tab,set]=useState(items.find(i=>i[0]===param('tab'))?.[0]||'mine')
  const [help,explain]=useState(false),[test,play]=useState<Entry>()
  const admin=me.admin&&(tab==='team'||tab==='models')
  const personal=useLoad(()=>api<Personal>('/compute'))
  const team=useLoad(()=>api<Team>('/compute/admin'),[tab],admin)
  const data=personal.data
  const refresh=()=>{personal.refresh();if(admin)team.refresh()}
  function go(v:string){set(v);changeParams({tab:v==='mine'?'':v});if(v==='mine'||v==='keys')personal.refresh()}
  return <div className="cc-page">
    <Heading title="算力中心" sub="团队共享模型，按人民币分配成员和工具额度">
      <Btn icon={CircleHelp} tone="quiet" onClick={()=>explain(true)}>使用说明</Btn>
      <IconBtn title="刷新用量" icon={RefreshCw} disabled={personal.loading||team.loading} onClick={refresh}/>
    </Heading>
    <Tabs items={items} active={tab} choose={go}/>
    <Feedback state={personal}/>
    {data&&<div className="stack cc-content">
      {tab==='mine'&&<>
        {!data.policy.enabled?
          <div className="panel padded cc-intro"><div className="cc-badge"><Cpu size={23}/></div>
            <div className="cc-name"><strong>个人算力尚未开通</strong><small>{me.admin?'请先接入模型，再为自己和团队成员分配使用权限。':'请联系管理员为你分配使用入口、模型和额度。'}</small></div>
            {me.admin&&<Btn icon={ShieldCheck} tone="primary" onClick={()=>go('models')}>配置模型</Btn>}
          </div>:<>
            <Meters usage={data.report.used} policy={data.policy}/>
            <div className="cc-hint"><span>个人预算 · 人民币 · 北京时间</span>
              <span>并发 {data.report.used.parallel} / {data.policy.parallel}　每分钟 {data.report.used.rpm} / {data.policy.rpm||'不限'} 次</span></div>
          </>}
        <Available data={data} go={go} play={play}/>
        {(data.policy.enabled||!!data.report.recent.length)&&<Trends report={data.report}/>}
      </>}
      {tab==='keys'&&<Access data={data} refresh={refresh}/>}
      {admin&&<><Feedback state={team}/>{team.data&&<Administration tab={tab} data={team.data} providers={data.providers} refresh={refresh}/>}</>}
    </div>}
    {test&&<PlayModel model={test} close={()=>play(undefined)} refresh={refresh}/>}
    {help&&<Guide admin={me.admin} close={()=>explain(false)}/>}
  </div>
}
