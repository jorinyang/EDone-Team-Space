import {useRef,useState} from 'react'
import {CalculatorButton,PriceFields,customValues} from './ComputePrice'
import {parseFen,PER_FEN,yuan} from './computeMoney.js'
import {ArrowUpRight, ChevronRight, CircleHelp, Cpu, ListFilter, Network, Plus, Settings2, Shield, Users} from 'lucide-react'
import {api, Btn, Empty, Field, fmt, linkTo, roles, SearchBox, Sheet, Status, Tabs, useAction, useApp} from './lib'
import {appIDs, apps, Dialog, KeyList, Limit, Member, Meters, Model, ModelChoices, Note, Policy, Scope, scopes, Team, toggle, Trends, limits} from './ComputeShared'

type Providers=Record<string,string>
type Editor=Dialog & {data:Team}
function ModelEditor({data,providers,item,close,refresh}:Editor & {providers:Providers,item?:Model}){
  const {toast}=useApp(),{run,busy}=useAction()
  const [direct,setDirect]=useState(!item||!!item.direct)
  const [channel,setChannel]=useState(item&&!item.direct?item.channel:data.channels[0]||'')
  const [provider,selectProvider]=useState(item?.provider||'openai')
  const [baseURL,setBaseURL]=useState(item?.direct?.base_url||'')
  const secret=useRef<HTMLInputElement>(null)
  const [hasKey,setHasKey]=useState(false)
  const [models,catalog]=useState<string[]>()
  const [query,filterModels]=useState('')
  const matches=(models||[]).filter(m=>m.toLowerCase().includes(query.trim().toLowerCase()))
  const [catalogError,setCatalogError]=useState('')
  const [pending,load]=useState(false)
  const [id,setId]=useState(item?.id||'')
  const [enabled,enable]=useState(item?.enabled??true)
  const [manual,override]=useState(!!item?.custom_price)
  const preset=data.prices[provider+':'+id.trim().toLowerCase()]
  const [title,name]=useState(item?.title||'')
  const [confirm,ask]=useState(false)
  const reuse=!!item?.direct&&item.direct.base_url===baseURL.trim()&&item.provider===provider
  const changed=!!item&&(direct?!reuse||hasKey:!!item.direct||item.channel!==channel)
  const https=/^https:\/\/[^\s/]+/i.test(baseURL.trim())
  const ready=direct?https&&(hasKey||reuse):data.channels.includes(channel)
  const duplicate=!item&&data.models.some(m=>m.id===id.trim())
  const canSave=!pending&&!!id.trim()&&!duplicate&&(ready||(!direct&&!!channel&&!enabled))&&(!enabled||manual||!!preset)&&(!changed||confirm)
  function resetCatalog(clearKey=false){
    if(clearKey&&secret.current){
      secret.current.value=''
      setHasKey(false)
    }
    if(!item&&models?.includes(id))setId('')
    catalog(undefined)
    setCatalogError('')
    ask(false)
  }
  function directFields(){
    return {provider,base_url:baseURL.trim(),api_key:secret.current?.value.trim()||undefined}
  }
  async function readCatalog(){
    load(true)
    filterModels('')
    catalog(undefined)
    setCatalogError('')
    try{
      const result=direct
        ?await api<{models:string[]}>('/compute/admin/direct-catalog',{...directFields(),
          ...(reuse&&!hasKey&&item?{id:item.id,revision:item.revision}:{})})
        :await api<{models:string[]}>('/compute/admin/catalog',{channel})
      catalog(result.models)
    }catch(e){setCatalogError((e as Error).message)}
    finally{load(false)}
  }
  const providerField=<Field label={direct?'模型厂商（Provider）':'模型厂商'}>
    <select name="provider" value={provider} onChange={e=>{if(direct&&e.target.value!==provider)resetCatalog(true);selectProvider(e.target.value)}}>
      {Object.entries(providers).map(([key,v])=><option key={key} value={key}>{direct&&key==='other'?'其他（OpenAI 兼容）':v}</option>)}
    </select>
  </Field>
  return <Sheet title={item?'编辑模型':'添加模型'} subtitle="模型与通道" noClose={busy} onClose={close}
    footer={<><Btn onClick={close} disabled={busy}>取消</Btn>
      <Btn type="submit" tone="primary" form="cc-model" loading={busy} disabled={!canSave}>保存模型</Btn></>}>
    <form id="cc-model" autoComplete="off" onSubmit={e=>{
      e.preventDefault()
      if(!canSave)return
      const form=new FormData(e.currentTarget)
      const model={id:id.trim(),enabled,revision:item?.revision||0,title:title.trim()||id.trim().slice(0,64),
        max_output:Number(form.get('max_output')),custom_price:customValues(form)}
      run(()=>direct?api('/compute/admin/direct-model',{...model,...directFields()})
        :api('/compute/admin/model',{...model,provider,channel}),()=>{toast('模型配置已保存');refresh();close()})
    }}>
      <fieldset className="stack" disabled={busy||pending}>
        <div className="cc-switch" role="group" aria-label="接入方式">
          <button type="button" aria-pressed={direct} onClick={()=>{if(!direct){resetCatalog();setDirect(true)}}}>API 直连</button>
          <button type="button" aria-pressed={!direct} onClick={()=>{if(direct){resetCatalog(true);setDirect(false)}}}>Sub2API 通道</button>
        </div>
        {direct?<>{providerField}
          <Field label="Base URL" hint="填写 OpenAI 兼容的公网 HTTPS 地址。仅填域名时自动补 /v1，其他路径按原样使用。">
            <input name="base_url" type="url" spellCheck={false} required maxLength={512} placeholder="例如 https://api.example.com/v1"
              value={baseURL} onChange={e=>{resetCatalog(true);setBaseURL(e.target.value)}}/>
          </Field>
          {baseURL.trim()&&!https&&<small className="cc-attention">请填写以 https:// 开头的完整地址。</small>}
          <Field label="API Key" hint={reuse?'已保存密钥。留空沿用，输入新密钥可替换。':'请先核对地址。读取列表时将向该地址发送密钥，保存后不会回显。'}>
            <input ref={secret} type="password" name="api_key" autoComplete="new-password" required={!reuse} maxLength={2048}
              placeholder={reuse?'留空沿用原密钥':'输入服务商密钥，无需 Bearer 前缀'}
              onChange={e=>{resetCatalog();setHasKey(!!e.target.value.trim())}}/>
          </Field>
        </>:<Field label="Sub2API 通道" hint="由运维配置通道及其分组密钥，此处仅显示名称。">
          <select value={channel} onChange={e=>{resetCatalog();setChannel(e.target.value)}}>
            {!ready&&<option value={channel}>{channel||'尚未配置'} · 不可用</option>}
            {data.channels.map(c=><option key={c}>{c}</option>)}
          </select>
        </Field>}
        {!direct&&!ready&&<Note warn>所选通道未配置。请选择 API 直连或联系运维配置通道。</Note>}
        {(!item||direct)&&<div className="stack tight">
          <div className="actions"><Btn icon={ListFilter} className="sm" disabled={!ready} loading={pending} onClick={readCatalog}>
            {direct?'读取模型列表':'读取通道模型'}</Btn><small>仅读取清单，不发送提问。</small></div>
          {catalogError&&<small className="cc-attention" role="alert">{catalogError}</small>}
          {models&&(!models.length?<small>未返回模型列表，{item?'请向服务商核对 ID。':'可手动填写已验证的模型 ID。'}</small>:
            item?<small role="status">已读取 {models.length} 个模型，{models.includes(item.id)?'包含当前模型。':'未找到当前模型，请向服务商核对 ID。'}</small>:
            <>
              {models.length>12&&<input type="search" aria-label="筛选模型列表" placeholder="按模型 ID 筛选" value={query}
                onChange={e=>filterModels(e.target.value)}/>}
              <select aria-label={direct?'从服务商选择模型':'从通道选择模型'} value={matches.includes(id)?id:''} onChange={e=>setId(e.target.value)}>
                <option value="">{direct?'选择模型':'选择通道模型'}（{matches.length}）</option>{matches.map(m=><option key={m}>{m}</option>)}
              </select>
              {models.length===500&&<small>只显示前 500 个模型，未列出的模型可手动填写 ID。</small>}
            </>)}
        </div>}
        <Field label="模型 ID" hint={item?'客户端使用此 ID。需要更换时请新增模型。':'从列表选择或手动填写实际模型 ID，保存后固定。'}>
          <input name="id" value={id} maxLength={120} required readOnly={!!item} spellCheck={false} placeholder="如 deepseek-chat" onChange={e=>setId(e.target.value)}/>
        </Field>
        {duplicate&&<Note warn>该模型已添加，请返回列表编辑。</Note>}
        {!direct&&providerField}
        <div className="cols-2">
          <Field label="显示名称"><input value={title} placeholder={id||'留空时使用模型 ID'} maxLength={64} onChange={e=>name(e.target.value)}/></Field>
          <Field label="单次最多输出 Token"><input name="max_output" type="number" required min={1} max={131072} defaultValue={item?.max_output||8500}/></Field>
        </div>
        <PriceFields preset={preset} custom={item?.custom_price} manual={manual} change={override} enabled={enabled}/>
        <label className="cc-check"><input type="checkbox" checked={enabled} onChange={()=>enable(!enabled)}/>启用模型</label>
        {changed&&<label className="cc-check"><input type="checkbox" checked={confirm} onChange={()=>ask(!confirm)}/>
          我已确认数据处理范围。原有成员和个人密钥将通过新配置访问此模型。</label>}
        <Note>成员还需获得工具和模型权限。启用前请核对厂商授权、协议兼容性与上游预算。</Note>
      </fieldset>
    </form>
  </Sheet>
}

function Catalog({data,providers,refresh}:{data:Team,providers:Providers,refresh:()=>void}){
  const [editing,edit]=useState<Model|'new'>(),[open,help]=useState(false)
  const [q,search]=useState('')
  const references=Object.entries(data.prices).map(([id,book])=>({id,book,title:providers[id.split(':')[0]]+' · '+id.slice(id.indexOf(':')+1)}))
  const custom=data.models.filter(m=>m.custom_price&&m.price).map(m=>({id:'custom:'+m.id,title:m.title+' · 自定义',book:m.price!}))
  const route=(m:Model)=>m.direct?'API 直连 · '+(m.direct.base_url||'地址缺失'):'通道 '+m.channel
  const models=data.models.filter(m=>[m.title,m.id,route(m),providers[m.provider]].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
  return <>
    <section className="panel padded stack">
      <div className="spread wrap"><h2 className="inline"><Network size={18}/>模型接入</h2>
        <div className="actions"><CalculatorButton items={[...custom,...references]}/><button className="link" onClick={()=>help(true)}><CircleHelp size={15}/>接入说明</button></div></div>
      <div className="actions"><Status tone="blue">API 直连</Status><small>添加模型时填写 Base URL 和 API Key，即可读取服务商的模型列表。</small></div>
      {data.channels.length>0?<div className="actions"><span>Sub2API 通道</span>{data.channels.map(c=><Status key={c} tone="blue">{c}</Status>)}</div>:
        data.warning&&<small>{data.warning}。仍可使用 API 直连。</small>}
    </section>
    <section className="panel">
      <header className="panel-head"><h2>团队模型 · {data.models.length}</h2>
        <Btn icon={Plus} tone="primary" onClick={()=>edit('new')}>添加模型</Btn></header>
      {data.models.length>5&&<div className="cc-search"><SearchBox value={q} onChange={search} placeholder="按名称、ID、通道或厂商搜索"/></div>}
      {!models.length?<Empty icon={Cpu} title={q?'没有匹配的模型':'尚未接入模型'}
        hint={q?'试试其他关键词。':'添加模型后，请在团队管理中分配权限和额度。'}/>:
        models.map(m=><button key={m.id} className="cc-line" onClick={()=>edit(m)}>
          <div className="cc-name"><strong>{m.title}</strong><small>{providers[m.provider]} · {m.id}</small>
            <small>{route(m)} · 输出上限 {fmt(m.max_output)} Token · {m.custom_price?'固定单价':m.price?.clock?'峰谷计价':m.price?'内置价目':'待核价'}</small></div>
          {m.enabled?(!m.price?<Status tone="amber">待核价</Status>:m.ready?<Status tone="green">已启用</Status>:<Status tone="amber">{m.direct?'待检查密钥':'通道缺失'}</Status>):<Status>已停用</Status>}
          <ChevronRight size={16}/></button>)}
    </section>
    {editing&&<ModelEditor data={data} providers={providers} item={editing==='new'?undefined:editing} close={()=>edit(undefined)} refresh={refresh}/>}
    {open&&<Sheet title="配置团队算力" subtitle="接入说明" onClose={()=>help(false)}>
      <div className="stack guide">
        <section><h3>1. 选择接入方式</h3><p>点击「添加模型」，选择 API 直连，填写厂商、OpenAI 兼容的 HTTPS 基础地址和团队授权的 API Key。请先核对地址与数据处理范围。若团队已配置 Sub2API，也可选择已有通道，由运维管理分组和密钥。</p></section>
        <section><h3>2. 选择模型并核价</h3><p>读取模型列表或手动填写模型 ID。读取清单不会试用模型。核对输出上限和人民币计价档。未匹配到内置价目时，选择「自定义固定单价」填写价格，或取消勾选「启用模型」后保存。</p></section>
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
