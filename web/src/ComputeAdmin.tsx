import {useState} from 'react'
import {CalculatorButton,PriceFields,customValues} from './ComputePrice'
import {parseFen,PER_FEN,yuan} from './computeMoney.js'
import {ArrowUpRight, ChevronRight, CircleHelp, Cpu, ListFilter, Network, Plus, Settings2, Shield, Users} from 'lucide-react'
import {api, Btn, Empty, Field, fmt, linkTo, roles, SearchBox, Sheet, Status, Tabs, useAction, useApp} from './lib'
import {appIDs, apps, Dialog, KeyList, Limit, Member, Meters, Model, ModelChoices, Note, Policy, Scope, scopes, Team, toggle, Trends, limits} from './ComputeShared'

type Providers=Record<string,string>
type Editor=Dialog & {data:Team}
function ModelEditor({data,providers,item,close,refresh}:Editor & {providers:Providers,item?:Model}){
  const {toast}=useApp(),{run,busy}=useAction()
  const [channel,setChannel]=useState(item?.channel||data.channels[0]||'')
  const [models,catalog]=useState<string[]>()
  const [id,setId]=useState(item?.id||'')
  const [enabled,enable]=useState(item?.enabled??true)
  const [provider,selectProvider]=useState(item?.provider||'other')
  const [manual,override]=useState(!!item?.custom_price)
  const preset=data.prices[provider+':'+id.trim().toLowerCase()]
  const [title,name]=useState(item?.title||'')
  const [confirm,ask]=useState(false)
  const changed=!!item&&item.channel!==channel
  const ready=data.channels.includes(channel)
  const duplicate=!item&&data.models.some(m=>m.id===id.trim())
  const [pending,load]=useState(false)
  return <Sheet title={item?'编辑模型':'添加模型'} subtitle="模型与通道" noClose={busy} onClose={close}
    footer={<><Btn onClick={close} disabled={busy}>取消</Btn>
      <Btn type="submit" tone="primary" form="cc-model" loading={busy} disabled={pending||!id.trim()||duplicate||(enabled&&(!ready||(!manual&&!preset)))||(changed&&!confirm)}>保存模型</Btn></>}>
    <form id="cc-model" className="stack" onSubmit={e=>{
      e.preventDefault()
      const form=new FormData(e.currentTarget)
      run(()=>api('/compute/admin/model',{id:id.trim(),channel,enabled,revision:item?.revision||0,
        title:title.trim()||id.trim().slice(0,64),provider,max_output:Number(form.get('max_output')),custom_price:customValues(form)}),
        ()=>{toast('模型配置已保存');refresh();close()})
    }}>
      <Field label="Sub2API 通道" hint="由运维配置通道及其分组密钥，此处仅显示名称。">
        <select value={channel} disabled={pending} onChange={e=>{setChannel(e.target.value);catalog(undefined);ask(false)}}>
          {!ready&&<option value={channel}>{channel||'尚未配置'} · 不可用</option>}
          {data.channels.map(c=><option key={c}>{c}</option>)}
        </select>
      </Field>
      {!item&&<div className="stack tight">
        <div className="actions"><Btn icon={ListFilter} className="sm" disabled={!ready||pending} loading={pending} onClick={async()=>{
          load(true)
          try{const d=await api<{models:string[]}>('/compute/admin/catalog',{channel});catalog(d.models)}
          catch(e){toast((e as Error).message,'err')}finally{load(false)}
        }}>读取通道模型</Btn><small>仅读取清单，不发送提问。</small></div>
        {models&&(!models.length?<small>通道未返回列表，可手动填写已验证的模型 ID。</small>:
          <select aria-label="从通道选择模型" value={models.includes(id)?id:''} onChange={e=>setId(e.target.value)}>
            <option value="">选择通道模型（{models.length}）</option>{models.map(m=><option key={m}>{m}</option>)}
          </select>)}
      </div>}
      <Field label="模型 ID" hint={item?'客户端使用此 ID。需要更换时请新增模型。':'填写网关实际接受的模型 ID，保存后固定。'}>
        <input value={id} maxLength={120} required readOnly={!!item} placeholder="如 deepseek-chat" onChange={e=>setId(e.target.value)}/>
      </Field>
      {duplicate&&<Note warn>该模型已添加，请返回列表编辑。</Note>}
      <Field label="显示名称"><input value={title} placeholder={id||'留空时使用模型 ID'} maxLength={64} onChange={e=>name(e.target.value)}/></Field>
      <div className="cols-2"><Field label="模型厂商">
        <select name="provider" value={provider} onChange={e=>selectProvider(e.target.value)}>{Object.entries(providers).map(([key,v])=><option key={key} value={key}>{v}</option>)}</select>
      </Field>
        <Field label="单次最多输出 Token"><input name="max_output" type="number" required min={1} max={131072} defaultValue={item?.max_output||8500}/></Field>
      </div>
      <PriceFields preset={preset} custom={item?.custom_price} manual={manual} change={override} enabled={enabled}/>
      <label className="cc-check"><input type="checkbox" checked={enabled} onChange={()=>enable(!enabled)}/>启用模型</label>
      {!ready&&<Note warn>所选通道未配置。可停用模型或选择其他通道。</Note>}
      {changed&&<label className="cc-check"><input type="checkbox" checked={confirm} onChange={()=>ask(!confirm)}/>
        我已确认数据处理范围。原有成员和密钥将通过新通道访问此模型。</label>}
      <Note>成员还需获得工具和模型权限。启用前请核对厂商授权、协议兼容性与上游预算。</Note>
    </form>
  </Sheet>
}

function Catalog({data,providers,refresh}:{data:Team,providers:Providers,refresh:()=>void}){
  const [editing,edit]=useState<Model|'new'>(),[open,help]=useState(false)
  const [q,search]=useState('')
  const references=Object.entries(data.prices).map(([id,book])=>({id,book,title:providers[id.split(':')[0]]+' · '+id.slice(id.indexOf(':')+1)}))
  const custom=data.models.filter(m=>m.custom_price&&m.price).map(m=>({id:'custom:'+m.id,title:m.title+' · 自定义',book:m.price!}))
  const models=data.models.filter(m=>[m.title,m.id,m.channel,providers[m.provider]].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
  return <>
    <section className="panel padded stack">
      <div className="spread wrap"><h2 className="inline"><Network size={18}/>网关通道</h2>
        <div className="actions"><CalculatorButton items={[...custom,...references]}/><button className="link" onClick={()=>help(true)}><CircleHelp size={15}/>接入说明</button></div></div>
      {data.warning?<Note warn>{data.warning}。请先完成服务端设置。</Note>:
        <div className="actions">{data.channels.map(c=><Status key={c} tone="blue">{c}</Status>)}<small>已配置 {data.channels.length} 个通道。可在添加模型时读取清单来检查连接。</small></div>}
      <div className="cc-path"><span>钉钉企业成员</span><ChevronRight size={13}/><strong>算力中心</strong>
        <ChevronRight size={13}/><span>Sub2API</span><ChevronRight size={13}/><span>厂商 API</span></div>
    </section>
    <section className="panel">
      <header className="panel-head"><h2>团队模型 · {data.models.length}</h2>
        <Btn icon={Plus} tone="primary" disabled={!data.channels.length} onClick={()=>edit('new')}>添加模型</Btn></header>
      {data.models.length>5&&<div className="cc-search"><SearchBox value={q} onChange={search} placeholder="按名称、ID、通道或厂商搜索"/></div>}
      {!models.length?<Empty icon={Cpu} title={q?'没有匹配的模型':'尚未接入模型'}
        hint={q?'试试其他关键词。':data.channels.length?'添加模型后，请在团队管理中分配权限和额度。':'请由运维配置通道后刷新本页。'}/>:
        models.map(m=><button key={m.id} className="cc-line" onClick={()=>edit(m)}>
          <div className="cc-name"><strong>{m.title}</strong><small>{providers[m.provider]} · {m.id}</small>
            <small>通道 {m.channel} · 输出上限 {fmt(m.max_output)} Token · {m.custom_price?'固定单价':m.price?.clock?'峰谷计价':m.price?'内置价目':'待核价'}</small></div>
          {m.enabled?(!m.price?<Status tone="amber">待核价</Status>:m.ready?<Status tone="green">已启用</Status>:<Status tone="amber">通道缺失</Status>):<Status>已停用</Status>}
          <ChevronRight size={16}/></button>)}
    </section>
    {editing&&<ModelEditor data={data} providers={providers} item={editing==='new'?undefined:editing} close={()=>edit(undefined)} refresh={refresh}/>}
    {open&&<Sheet title="配置团队算力" subtitle="接入说明" onClose={()=>help(false)}>
      <div className="stack guide">
        <section><h3>1. 由运维接入上游</h3><p>在私有 Sub2API 配置允许团队使用的厂商 API，设置分组、预算与服务密钥。将受限分组密钥写入服务器 EDONE_SUB2API_CONFIG 指定的文件，每个通道取一个唯一名称。</p></section>
        <section><h3>2. 添加模型</h3><p>刷新本页，选择通道，读取模型清单或输入网关接受的模型 ID，核对厂商、输出上限与计价档。没有内置价目时，须先设置人民币单价。通道名称只说明配置已加载，实际调用请用小额度账号验证。</p></section>
        <section><h3>3. 分配权限</h3><p>在「团队管理」启用全团队，设置共享上限，再为指定员工勾选入口和模型。建议先为自己开通网页试用，确认模型响应和用量统计。</p></section>
        <section><h3>4. 接入课堂</h3><p>选择支持 Chat Completions 的课堂模型并授权相关教师。课间由运维同步切换工作台与课堂服务，使用虚构资料验收。开启后不会回退到课堂原有厂商密钥。</p></section>
      </div>
    </Sheet>}
  </>
}

const titles:Record<Limit,string>={day_requests:'每日请求次数',day_fen:'每日额度（元）',week_fen:'每周额度（元）',
  month_fen:'每月额度（元）',rpm:'每分钟请求次数',parallel:'最大并发数'}
function LimitEditor({data,policy,member,refresh,close}:Editor & {policy:Policy,member?:Member}){
  const {toast}=useApp(),{run,busy}=useAction()
  const [enabled,enable]=useState(policy.enabled)
  const [selected,choose]=useState(policy.models)
  const [allowed,assign]=useState(policy.apps)
  const [all,any]=useState(!member&&!policy.models.length)
  const [confirm,agree]=useState(false)
  const course=policy.id==='courses'
  const models=!member&&!course&&all?[]:selected
  const restrict=member&&policy.enabled&&policy.apps.includes('client')&&
    (!enabled||!allowed.includes('client')||policy.models.some(m=>!models.includes(m)))
  const missing=!!member&&(!member.active||!member.granted)
  const invalid=enabled&&(missing||!!member&&(!models.length||!allowed.length)||course&&models.length!==1)
    ||!course&&!member&&!all&&!models.length||!!restrict&&!confirm
  const title=member?member.name:scopes[policy.id as Scope]
  return <Sheet title={title+' · 权限与额度'} subtitle={member?'成员设置':'共享策略'} noClose={busy} onClose={close}
    footer={<><Btn onClick={close} disabled={busy}>取消</Btn>
      <Btn tone="primary" loading={busy} form="cc-policy" type="submit" disabled={invalid}>保存设置</Btn></>}>
    <form className="stack cc-form" id="cc-policy" onSubmit={e=>{
      e.preventDefault()
      if(invalid)return
      const form=new FormData(e.currentTarget)
      const values=Object.fromEntries(Object.keys(limits).map(k=>[k,k.endsWith('_fen')?parseFen(form.get(k)):Number(form.get(k))]))
      if(Object.values(values).includes(null)){toast('请填写人民币金额，最多两位小数，最高 100 万元','err');return}
      run(()=>api('/compute/admin/policy',{...policy,...values,enabled,apps:allowed,models}),
        ()=>{toast(title+'的设置已保存');refresh();close()})
    }}>
      <label className="cc-check cc-enable"><input type="checkbox" checked={enabled} disabled={missing&&!enabled} onChange={()=>enable(!enabled)}/>
        {member?'开通个人算力':'启用'+title}</label>
      {missing&&<Note warn>账号已停用或算力中心权限已关闭。请先在成员权限中核对账号。</Note>}
      {member&&<div className="stack tight">
        <strong>可用入口</strong>
        <div className="actions">{appIDs.map(a=><label key={a} className="cc-check">
          <input type="checkbox" checked={allowed.includes(a)} onChange={()=>assign(toggle(allowed,a))}/>{apps[a]}
        </label>)}</div>
      </div>}
      {course?<><Field label="课堂统一模型" hint="请选择支持 Chat Completions 的模型，并向相关教师授权。">
        <select value={models[0]||''} onChange={e=>choose(e.target.value?[e.target.value]:[])}>
          <option value="">请选择</option>{data.models.map(m=>
            <option key={m.id} value={m.id}>{m.title} · {m.id}{!m.enabled||!m.ready?'（不可用）':''}</option>)}
        </select>
      </Field>{data.models.some(m=>m.id===models[0]&&m.max_output<8500)&&<Note warn>课堂出题会请求 6,000 Token，空回复重试时最多 8,500。请核对模型能力与输出上限。</Note>}
      {!data.course_bridge&&<Note warn>课堂服务尚未切换。保存后请由运维在课间启用统一入口。</Note>}</>:
        <div className="stack tight">
          <strong>可用模型</strong>
          {!member&&<label className="cc-check"><input type="checkbox" checked={all} onChange={()=>any(!all)}/>允许全部已启用模型，含将来新增的模型</label>}
          {(member||!all)&&<ModelChoices items={data.models} chosen={selected} set={choose}/>}
          {member&&<small>只开放团队、入口与个人都允许的模型。开通时至少选择一个入口和一个模型。</small>}
        </div>}
      <div className="stack tight">
        <strong>人民币预算与请求限制</strong>
        <small>金额精确到分。除并发数外，填 0 表示该项不限。按北京时间每日、周一及每月 1 日零点重置。</small>
        <div className="cc-fields">
          {(Object.keys(limits) as Limit[]).map(k=><Field key={k} label={titles[k]}>
            {k.endsWith('_fen')?<input type="text" inputMode="decimal" name={k} required defaultValue={(policy[k]/100).toFixed(2)}
              pattern="(?:[0-9]{1,7}(?:[.][0-9]{0,2})?|[.][0-9]{1,2})" title="请使用元，最多两位小数"/>:
              <input type="number" name={k} required defaultValue={policy[k]} min={k==='parallel'?1:0}
              max={k==='parallel'?1000:k==='rpm'?100000:1e12} step={1}/>}</Field>)}
        </div>
      </div>
      {restrict&&<label className="cc-check cc-caution"><input type="checkbox" checked={confirm} onChange={()=>agree(!confirm)}/>
        我已了解，收回权限将永久缩小或撤销受影响的个人密钥。</label>}
      {policy.enabled&&!enabled&&!member&&<Note warn>保存后将暂停{title}的新调用，已有个人密钥会保留。</Note>}
    </form>
  </Sheet>
}

function PolicyTable({data,refresh}:{data:Team,refresh:()=>void}){
  const [edit,set]=useState<{policy:Policy,member?:Member}>(),[q,search]=useState('')
  const members=data.members.filter(u=>(u.name+' '+u.id).toLowerCase().includes(q.trim().toLowerCase()))
  return <>
    <section className="panel">
      <header className="panel-head"><h2>共享额度</h2><Shield size={17}/></header>
      <p>站内应用包括知识库、上下文、听记等功能。每笔用量只记一次，同时受团队、入口和个人限额约束。新成员需管理员开通。</p>
      {data.scopes.map(rule=>{
        const id=rule.id as Scope,used=data.used[id]
        return <button key={id} className="cc-line" onClick={()=>set({policy:rule})}>
          <div className="cc-name">
            <strong>{scopes[id]}</strong><small>{id==='courses'?(rule.models[0]||'待指定模型'):(rule.models.length?rule.models.length+' 个模型':'全部已启用模型')}
              {id==='courses'&&!data.course_bridge?' · 课堂未切换':''} · 并发 {used.parallel} / {rule.parallel}</small>
          </div>
          <div className="cc-number"><span>今日 {yuan(used.day_nano)} / {rule.day_fen?yuan(rule.day_fen*PER_FEN):'不限'}</span>
            <small>本月 {yuan(used.month_nano)} / {rule.month_fen?yuan(rule.month_fen*PER_FEN):'不限'}</small></div>
          <Status tone={rule.enabled?'green':''}>{rule.enabled?'已启用':'已关闭'}</Status><Settings2 size={16}/>
        </button>
      })}
    </section>
    <section className="panel">
      <header className="panel-head"><h2>成员与额度 · {data.members.length}</h2>
        <a className="link" href={linkTo('mcp',{tab:'people'})}>成员权限<ArrowUpRight size={14}/></a></header>
      <div className="cc-search"><SearchBox value={q} onChange={search} placeholder="搜索成员姓名或账号"/></div>
      {members.map(user=>{
        const rule=user.policy
        return <button key={user.id} className="cc-line" onClick={()=>set({policy:rule,member:user})}>
          <div className="cc-name"><strong>{user.name} <small>{roles[user.role]}</small></strong>
            <small>{rule.enabled?rule.apps.map(a=>apps[a]).join('、')+' · '+rule.models.length+' 个模型':'尚未分配'} · {user.id}</small></div>
          <div className="cc-number">今日 {fmt(user.used.day_requests)} 次<small>本月 {yuan(user.used.month_nano)} / {rule.month_fen?yuan(rule.month_fen*PER_FEN):'不限'}</small></div>
          {!user.active?<Status>已停用</Status>:!user.granted?<Status tone="amber">无权限</Status>:rule.enabled?<Status tone="green">已开通</Status>:<Status>未开通</Status>}
          <ChevronRight size={16}/>
        </button>
      })}
      {!members.length&&<div className="cc-blank"><Users size={22}/>没有匹配的成员</div>}
    </section>
    {edit&&<LimitEditor data={data} {...edit} close={()=>set(undefined)} refresh={refresh}/>}
  </>
}

function GatewayCaps({data,detail}:{data:Team,detail:boolean}){
  const show=(n:number)=>'$'+(n/1e9).toFixed(6).replace(/(\.\d{2}[0-9]*?)0+$/,'$1')
  return <>{data.protection?.map(rule=>{
    const review=rule.windows.some(w=>w.review)
    if(!detail&&!review)return null
    return <div key={rule.channel} role={review?'alert':undefined}><Note warn={review}>
      <strong>私有网关保护 · {rule.channel}{review?' · 已达 80%，请复核':''}</strong>
      <p>{rule.windows.map(w=>w.label+' '+show(w.used_nano)+' / '+show(w.limit_nano)).join('　')}</p>
      <small>按网关内部单价估算，含在途预留。累计额不会自动重置。接近上限时请运维核对服务密钥和内部余额。成员的人民币用量只记一次。</small>
    </Note></div>
  })}</>
}

export default function Administration({data,providers,tab,refresh}:{data:Team,providers:Providers,tab:string,refresh:()=>void}){
  const [view,choose]=useState('settings')
  if(tab==='models')return <Catalog data={data} providers={providers} refresh={refresh}/>
  const team=data.scopes.find(s=>s.id==='team')!
  return <>
    <Tabs compact items={[['settings','权限与限额'],['report','团队用量'],['keys','成员密钥']]} active={view} choose={v=>{choose(v);refresh()}}/>
    {!team.enabled&&<Note warn>团队共享尚未开启。请配置模型和额度，再到「权限与限额」启用全团队。</Note>}
    <GatewayCaps data={data} detail={view==='report'}/>
    {view==='settings'?<PolicyTable data={data} refresh={refresh}/>:view==='report'?<>
      <Meters usage={data.report.used} policy={team}/><Trends report={data.report} team/>
    </>:<KeyList items={data.keys} refresh={refresh} team/>}
  </>
}
