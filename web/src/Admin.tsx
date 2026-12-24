import React,{useEffect,useRef,useState} from "react"
import {Activity,ArrowRight,ArrowUpRight,Ban,BookOpen,Box,Check,CheckCircle2,ChevronDown,ChevronRight,CircleHelp,Code2,Copy,Database,Dot,ExternalLink,Eye,EyeOff,Fingerprint,History,KeyRound,Link2,LoaderCircle,LockKeyhole,Monitor,MoreHorizontal,Network,PenLine,Plus,RefreshCw,Search,Server,Shield,ShieldCheck,SlidersHorizontal,TerminalSquare,Trash2,UserPlus,UsersRound,Wrench,X} from "lucide-react"
import {api,Btn,call,can,changeParams,cls,CopyBtn,Empty,External,Feedback,Field,formVals,groupOf,groups,IconBtn,linkTo,Markdown,Mono,Obj,param,publicPath,roles,SearchBox,Sheet,Status,Tabs,textDate,useApp,useAction,useDebounce,useLoad,useTool,Pager,fmt,bytes,errText} from "./lib"
import "./admin.css"
import {ToolPicker} from "./ToolPicker"
import {OAuthSetup} from "./OAuthSetup"
import {ToolInfo} from "./ToolInfo"
import {CodexSetup} from "./CodexSetup"
import {JsonSetup,PersonalConfig} from "./JsonSetup"

const endpoint="https://mcp.team.example.test/mcp"
function CreateToken({tools,close,issued}:{tools:Obj[],close:()=>void,issued:(r:Obj)=>void}){
  const {me}=useApp()
  const a=useAction()
  const available=tools.filter(t=>can(me,t.name)&&!t.web_only)
  const initialSuite=['contest','catering'].find(x=>x===param("suite"))
  const [selected,S]=useState<string[]>(available.filter(t=>initialSuite?t.name.startsWith(initialSuite+"."):['kb.stats','kb.search','kb.read','case.list','case.read','skill.list','skill.read','skill.manifest'].includes(t.name)).map(t=>t.name))
  function preset(prefix:string[]){
    S(available.filter(t=>prefix.some(k=>t.name.startsWith(k))).map(t=>t.name))
  }
  return <Sheet title="新建个人令牌" subtitle="按设备或 Agent 单独授权" wide onClose={close}>
    <form className="stack" onSubmit={e=>{e.preventDefault()
      const fields=formVals(e.currentTarget)
      a.run(()=>api('/tokens',{label:fields.label,scopes:selected,days:+fields.days}),issued)
    }}>
      <div className="cols-2">
        <Field label="令牌名称"><input name="label" placeholder="例如 · 办公电脑 Codex" autoFocus required maxLength={100}/></Field>
        <Field label="有效期"><select name="days" defaultValue="90">{[7,30,90,180,365].map(n=><option key={n} value={n}>{n} 天</option>)}</select></Field>
      </div>
      <div className="actions">
        <small>按用途预选</small>
        <Btn className="sm" onClick={()=>preset(['contest.'])}>AI 大赛运营</Btn>
        <Btn className="sm" onClick={()=>preset(['catering.'])}>餐饮行业</Btn>
        <Btn className="sm" onClick={()=>preset(['oss.'])}>开源项目</Btn>
        <Btn className="sm" onClick={()=>preset(['kb.search','kb.read','kb.list','case.','skill.list','skill.read','skill.manifest'])}>检索与备课</Btn>
        <Btn className="sm" onClick={()=>preset(['session.','context.','canvas.','memory.','minutes.list','minutes.read'])}>会话协作</Btn>
        <Btn className="sm" onClick={()=>preset(['memory.incoming','memory.status','memory.index','memory.section','context.pending','context.receipt'])}>文件交接与回执</Btn>
        <Btn className="sm" onClick={()=>preset(['session.list','session.get','context.inbox','context.pull','minutes.list','minutes.read'])}>A2A 只读</Btn>
        <Btn className="sm" onClick={()=>preset(['minutes.','session.list','session.get'])}>听记双发布</Btn>
        <Btn className="sm" onClick={()=>preset(['course.'])}>课程运营</Btn>
      </div>
      <ToolPicker tools={available} selected={selected} change={S}/>
      {selected.includes('session.get')&&<small>{selected.includes("minutes.read")?'可读取团队已公开的听记。若只需普通会话，可移除 minutes.read。':'未授予 minutes.read。会话地图和交接同步将跳过听记。'}</small>}
      <small>成员权限发生变化后，令牌仍受最新授权限制。后续新增的工具不会自动加入。</small>
      <div className="actions"><Btn onClick={close}>取消</Btn><Btn type="submit" icon={KeyRound} tone="primary" disabled={!selected.length} loading={a.busy}>生成令牌</Btn></div>
    </form>
  </Sheet>
}
function Secret({record,close}:{record:Obj,close:()=>void}){
  const [show,S]=useState(false),[saved,K]=useState(false)
  return <Sheet title="请保存个人令牌" modal noClose onClose={()=>{if(saved)close()}} footer={<Btn tone="primary" disabled={!saved} onClick={close}>完成</Btn>}>
    <div className="stack">
      <p className="warn">密钥只在此时显示一次。请放入设备的凭据管理器，不要贴进聊天、共享文档或仓库。</p>
      <div className="stack tight"><strong>环境变量名</strong>
        <div className="token-copy"><code>EDONE_MCP_TOKEN</code><CopyBtn text="EDONE_MCP_TOKEN" label="复制变量名"/></div>
        <small>Codex 配置里的 bearer_token_env_var 始终保留这个变量名。</small>
      </div>
      <strong>环境变量值 · 仅保存到本人的设备或工作区密钥</strong>
      <div className="token-copy"><code>{show?record.token:record.token.slice(0,10)+'••••••••••••••••••••'}</code>
        <div className="row"><IconBtn title={show?"隐藏密钥":"显示密钥"} icon={show?EyeOff:Eye} onClick={()=>S(!show)}/><CopyBtn text={record.token} label="复制令牌值"/></div>
      </div>
      <small>授权 {record.scopes.length} 项 · 到期日 {textDate(record.expires)}</small>
      <PersonalConfig token={record.token} endpoint={endpoint} suite={["contest","catering"].find(x=>record.scopes.length&&record.scopes.every((k:string)=>k.startsWith(x+".")))}/>
      <label className="check"><input type="checkbox" checked={saved} onChange={e=>K(e.target.checked)}/>我已妥善保存，或已知关闭后需要重新生成。</label>
    </div>
  </Sheet>
}
function Guide(){
  const [kind,K]=useState("oauth")
  const [full,D]=useState(false)
  const url=full?endpoint+'/full':endpoint
  return <div className="panel padded stack">
    <div className="spread wrap"><h3>接入 Agent</h3><Tabs compact active={kind} choose={K} items={[["oauth","OAuth"],["json","令牌 JSON"],["codex","Codex"],["http","HTTP"],["a2a","A2A"],["bridge","本地桥接"]]}/></div>
    {kind!=="a2a"&&<>
      <div className="spread wrap"><b>工具加载方式</b>
        <Tabs compact active={full?"all":"lazy"} choose={v=>D(v==="all")} items={[["lazy","按需加载"],["all","完整列表"]]}/>
      </div>
      {full?<p className="soft-text">适合依赖具体工具名的客户端。首次连接会加载这枚令牌可用的全部业务工具参数。</p>:
        <div className="stack tight">
          <p className="soft-text">先查目录，再加载选中工具的参数。读取和写入分开授权，只有只读权限时不会显示写入入口。</p>
          <details className="disclosure"><summary>查看 Agent 按需调用示例</summary>
            <div className="stack tight">
              <p>把下面这段话交给 Agent，或在「工具注册表」选中一项查看完整调用示例。</p>
              <Mono copy value="用 edone.catalog 按关键词「检索」找工具，只用 edone.describe 加载 kb.search 的定义。按返回的 schema_id 和 inputSchema 调用 edone.read，检索「课程设计」，只返回 3 条来源。没有权限就停止。"/>
              <small>调用 edone.write 前请核对目标与影响。版本变化后需重新加载参数。</small>
            </div>
          </details>
        </div>}
    </>}
    {kind==="oauth"?<OAuthSetup url={url}/>:kind==="json"?<JsonSetup url={url}/>:kind==="codex"?<CodexSetup url={url}/>:
    kind==="http"?<><p>在支持 Streamable HTTP 的 MCP 客户端添加下列地址。使用 Bearer 认证，值为本人的令牌。</p><Mono value={url} copy/>
      <Mono value={'Authorization: Bearer <个人令牌>'}/><small>备用入口为 {url.replace("mcp.team.example.test","api.team.example.test")}。不要把令牌写进 URL。</small></>:
    kind==="a2a"?<><p>在支持 A2A 的框架中添加下方 Agent Card。新建令牌时选择「A2A 只读」，通过 Bearer 验证身份。</p>
      <Mono value="https://api.team.example.test/.well-known/agent-card.json" copy/>
      <small>支持 A2A 1.0 · JSON-RPC · SendMessage。仅可查看已披露的会话和有效引用。使用本地桥接包也可测试。</small>
      <Mono copy value={'python edone_bridge.py a2a --scope team\npython edone_bridge.py sync --a2a --target 目标会话编号 --window-file 窗口文件绝对路径'}/></>:
    <><p>本地桥接可以把所选会话的交接、撤回提示和记忆同步为文件。它只在运行时读取你明确指定的任务，不扫描聊天记录。</p>
      <a className="link" href="/files/bridge/edone" download><TerminalSquare size={15}/>下载 Python 桥接与接入说明<ArrowRight size={15}/></a>
      <Mono copy value={'python edone_bridge.py tools --q 听记\npython edone_bridge.py describe minutes.list\npython edone_bridge.py sync --target 会话编号 --window-file 窗口文件绝对路径\npython edone_bridge.py stdio'+(full?' --full':'')}/></>}
    {(kind==="a2a"||kind==="bridge"||kind==="stdio")&&<small>窗口文件由本机宿主提供。也可用 --window-tokens 和 --used-tokens 传本轮实测值。缺少用量时停止注入。容量不足时先在本机压缩，再复检。</small>}
    <small>建议先用 kb.search 测试只读访问。仅在需要发布或修改时授权对应的写入工具。</small>
  </div>
}

function Tokens({tools}:{tools:Obj[]}){
  const {toast}=useApp()
  const tokens=useLoad(()=>api('/tokens'))
  const [add,A]=useState(false),[record,S]=useState<Obj>(),[action,C]=useState<Obj>(),[scopes,P]=useState<Obj>()
  const run=useAction()
  function issue(v:Obj){A(false);C(undefined);S(v);tokens.refresh()}
  return <div className="stack">
    <Guide/>
    <div className="panel">
      <div className="panel-head"><h2>已授权的应用与设备</h2><Btn icon={Plus} tone="primary" disabled={!tools.length} onClick={()=>A(true)}>新建令牌</Btn></div>
      <Feedback state={tokens} empty={!tokens.data?.items.length}><Empty icon={KeyRound} title="暂无已授权的应用" hint="在客户端发起 OAuth 登录，或为不支持授权的设备新建个人令牌。"/></Feedback>
      {tokens.data?.items.map((t:Obj)=>{
        const live=!t.revoked&&t.expires>Date.now()/1000
        return <div className="token-row" key={t.id}>
          <div className="row"><span className="control-icon"><Monitor size={19}/></span><div className="grow"><strong>{t.label}</strong><small>{t.oauth_client?"OAuth 授权":"个人令牌 · "+t.prefix+"…"}　·　{textDate(t.created)} 创建</small></div></div>
          <span><Status tone={live?"green":""}>{live?'有效':t.revoked?'已撤销':'已过期'}</Status></span>
          <div><button className="link" onClick={()=>P(t)}>{t.scopes.length} 项工具</button><small>到期 {textDate(t.expires)}</small></div>
          <div><small>上次调用</small><span>{textDate(t.last_used,true)}</span></div>
          <div className="actions end">{live&&<>{!t.oauth_client&&<Btn className="sm" icon={RefreshCw} onClick={()=>C({t,kind:"rotate"})}>重新生成</Btn>}<Btn className="sm" onClick={()=>C({t,kind:"revoke"})}>撤销</Btn></>}</div>
        </div>
      })}
    </div>
    {add&&<CreateToken tools={tools} close={()=>A(false)} issued={issue}/>}
    {record&&<Secret record={record} close={()=>S(undefined)}/>}
    {scopes&&<Sheet title={scopes.label} subtitle="授权工具上限" onClose={()=>P(undefined)}>
      {scopes.oauth_client&&<div className="note">OAuth · {scopes.resource}<br/>客户端标识 <code>{scopes.oauth_client}</code><br/>本次访问令牌到期 {textDate(scopes.access_expires,true)}<br/>授权到期 {textDate(scopes.expires,true)}</div>}
      {scopes.scopes.map((n:string)=><div key={n} className="scope-line"><code>{n}</code><small>{tools.find(v=>v.name===n)?.description||'当前不可用'}</small></div>)}
    </Sheet>}
    {action&&<Sheet title={action.kind==="rotate"?"重新生成令牌？":action.t.oauth_client?"撤销应用授权？":"撤销令牌？"} modal onClose={()=>C(undefined)}
      footer={<><Btn onClick={()=>C(undefined)}>取消</Btn><Btn tone="danger" loading={run.busy} onClick={()=>run.run(()=>api('/tokens/'+action.t.id+'/'+action.kind,{}),r=>{
        if(r.token)issue(r);else{C(undefined);toast("旧令牌已失效");tokens.refresh()}
      })}>确认{action.kind==="rotate"?"重新生成":"撤销"}</Btn></>}>
      <p>「{action.t.label}」{action.t.oauth_client?"将无法继续使用或刷新本次授权。":"的旧令牌将立即失效。"}{action.kind==="rotate"&&'新令牌有效期 90 天，权限以原有范围和当前成员权限的交集为准。请同时更新客户端配置。'}</p>
    </Sheet>}
  </div>
}

function Registry({tools}:{tools:Obj[]}){
  const {me}=useApp(),[q,Q]=useState(""),[kind,K]=useState(""),[entry,E]=useState<Obj>()
  const visible=tools.filter(t=>(!kind||t.name.split('.')[0]===kind)&&(t.description+t.name).toLowerCase().includes(q.trim().toLowerCase()))
  return <div className="stack">
    <div className="spread wrap">
      <div className="row"><select value={kind} aria-label="选择中心" onChange={e=>K(e.target.value)}><option value="">全部工具组</option>{Object.entries(groups).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select>
        <small>{visible.length} 项</small></div>
      <div className="limited-search"><SearchBox value={q} onChange={Q} placeholder="工具名称或用途"/></div>
    </div>
    <div className="panel tools-list">
      {visible.length===0&&<Empty title="未找到可用工具"/>}
      {visible.map(t=><button key={t.name} className="registry-row" onClick={()=>E(t)}>
        <div><small>{groupOf(t.name)}</small><code>{t.name}</code></div><p>{t.description}</p>
        <div><Status tone={t.write?"amber":"green"}>{t.web_only?'仅网页':t.write?'写入':'只读'}</Status>{!can(me,t.name)&&<Status>无权限</Status>}</div><ChevronRight size={16}/>
      </button>)}
    </div>
    {entry&&<Sheet title={entry.name} subtitle={groupOf(entry.name)} onClose={()=>E(undefined)} wide>
      <div className="stack"><p>{entry.description}</p><div className="actions">
        <Status tone={entry.write?"amber":"green"}>{entry.write?'会修改数据':'只读'}</Status>{entry.loop&&<Status tone="blue">允许编排</Status>}
        {entry.web_only&&<Status>仅网页操作，不能授予 Agent</Status>}
        <small>默认角色 · {entry.roles.map((r:string)=>roles[r]).join('、')}</small></div>
        <ToolInfo key={entry.name} name={entry.name}/>
      </div>
    </Sheet>}
  </div>
}
function EditMember({person,tools,close,saved}:{person:Obj,tools:Obj[],close:()=>void,saved:()=>void}){
  const {me,toast}=useApp()
  const [role,R]=useState<string>(person.role),[active,A]=useState<boolean>(!!person.active)
  const [grants,G]=useState<Obj>(person.grants),[q,Q]=useState(""),[kind,K]=useState("")
  const a=useAction()
  const sessions=useLoad(()=>api('/tokens?uid='+person.id))
  const [revoke,V]=useState('')
  function set(name:string,value:string){const g={...grants};if(!value)delete g[name];else g[name]=value==="yes";G(g)}
  return <Sheet title={person.name} subtitle="角色与逐项授权" wide onClose={close} footer={<><Btn onClick={close}>取消</Btn><Btn tone="primary" loading={a.busy} onClick={()=>a.run(()=>api('/members/'+person.id,{role,active,grants}),saved)}>保存权限</Btn></>}>
    <div className="stack">
      <div className="spread wrap"><Field label="角色"><select disabled={me.id===person.id} value={role} onChange={e=>R(e.target.value)}>{Object.entries(roles).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></Field>
      <label className="check"><input type="checkbox" checked={active} disabled={me.id===person.id} onChange={e=>A(e.target.checked)}/>允许登录与调用</label></div>
      {!active&&<p className="warn">停用会撤销其登录状态和个人令牌，停用工作流并收回公开会话。</p>}
      <details className="disclosure"><summary>管理设备令牌</summary>
        {sessions.data?.items.filter((t:Obj)=>!t.revoked).map((t:Obj)=><div key={t.id} className="spread scope-line"><span>{t.label} · {t.prefix}…</span>
          {revoke!==t.id?<Btn onClick={()=>V(t.id)}>撤销</Btn>:<div className="row"><Btn onClick={()=>V("")}>取消</Btn><Btn tone="danger" onClick={()=>a.run(()=>api('/tokens/'+t.id+'/revoke',{}),()=>{toast("令牌已撤销");sessions.refresh()})}>立即撤销</Btn></div>}</div>)}
        {!sessions.data?.items.some((t:Obj)=>!t.revoked)&&<small>没有使用中的令牌</small>}
      </details>
      <div className="row"><select value={kind} aria-label="筛选工具组" onChange={e=>K(e.target.value)}><option value="">全部工具组</option>{Object.entries(groups).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select><SearchBox value={q} onChange={Q} placeholder="筛选能力"/></div>
      <small>继承项跟随角色，单独允许或拒绝会覆盖角色默认值。个人令牌的权限不能超过当前成员权限。</small>
      <div>{tools.filter(t=>(!kind||t.name.split('.')[0]===kind)&&(t.name+t.description).toLowerCase().includes(q.toLowerCase())).map(t=><div className="access-line" key={t.name}>
        <div className="grow"><code>{t.name}</code><small>{t.description}</small></div>
        <select aria-label={t.name+" 权限"} value={grants[t.name]===undefined?"":grants[t.name]?"yes":"no"} onChange={e=>set(t.name,e.target.value)}>
          <option value="">继承 · {t.roles.includes(role)?"允许":"拒绝"}</option><option value="yes">单独允许</option><option value="no">单独拒绝</option>
        </select>
      </div>)}</div>
    </div>
  </Sheet>
}
function Members({tools}:{tools:Obj[]}){
  const {toast}=useApp()
  const people=useLoad(()=>api('/members'))
  const [selected,S]=useState<Obj>(),[add,A]=useState(false),a=useAction()
  return <div className="panel">
    <div className="panel-head"><h2>团队成员</h2><Btn icon={UserPlus} onClick={()=>A(true)}>登记成员</Btn></div>
    <p>企业成员首次登录后自动加入，也可按钉钉用户 ID 提前分配权限。</p>
    <Feedback state={people}/>
    {people.data?.items.map((p:Obj)=><button key={p.id} onClick={()=>S(p)} className="member-line">
      <div className="user"><span className="avatar">{p.name[0]}</span><div><b>{p.name}</b><small>{p.seen?'最近登录 '+textDate(p.seen,true):'尚未登录'}</small></div></div>
      <span><Status tone={!p.active?'red':p.role==='admin'?'blue':'green'}>{p.active?roles[p.role]:"已暂停"}</Status></span>
      <small>{p.credentials} 个令牌 · {Object.keys(p.grants).length} 项单独授权</small>
      <span className="link">配置权限<ChevronRight size={15}/></span>
    </button>)}
    {selected&&<EditMember person={selected} tools={tools} close={()=>S(undefined)} saved={()=>{S(undefined);toast("权限已更新");people.refresh()}}/>}
    {add&&<Sheet title="登记企业成员" modal onClose={()=>A(false)}>
      <form className="stack" onSubmit={e=>{e.preventDefault();const f=formVals(e.currentTarget)
        a.run(()=>api('/members',f),r=>{toast('已核验 '+r.name);A(false);people.refresh()})
      }}>
        <Field label="钉钉 UserID"><input name="ding" required placeholder="企业内成员的 UserID"/></Field>
        <Btn type="submit" tone="primary" loading={a.busy}>核验并登记</Btn>
      </form>
    </Sheet>}
  </div>
}
function Audit(){
  const {me}=useApp()
  const [history,H]=useState<number[]>([]),[q,Q]=useState(""),query=useDebounce(q)
  const cursor=history.at(-1)
  const state=useLoad(()=>api('/audit?limit=50&action='+encodeURIComponent(query)+(cursor?'&before='+cursor:'')),[cursor,query])
  const items:Obj[]=state.data?.items||[]
  return <div className="stack">
    <div className="spread wrap"><small>{me.admin?'团队操作记录':'我的操作记录'} · 审计仅保留调用元数据</small>
      <div className="row"><SearchBox value={q} onChange={v=>{Q(v);H([])}} placeholder="按工具或操作筛选"/><IconBtn title="刷新记录" icon={RefreshCw} onClick={state.refresh}/></div></div>
    <div className="panel audit-list">
      <Feedback state={state} empty={!items.length}/>
      {items.map(r=><div key={r.seq} className="audit-line">
        <small>{textDate(r.time,true)}</small><div><b>{r.actor}</b><small>{r.channel.toUpperCase()}</small></div><div><code>{r.action}</code>{r.target&&<small>{r.target}</small>}</div>
        <div><Status tone={r.result?.startsWith('error')?'red':r.result==='ok'?'green':''}>{r.result}</Status></div>
        <small>{r.duration} ms</small>
      </div>)}
    </div>
    <div className="actions end"><Btn disabled={!history.length} onClick={()=>H(history.slice(0,-1))}>较新记录</Btn><Btn disabled={items.length<50} onClick={()=>H([...history,items.at(-1)?.seq])}>更早记录</Btn></div>
  </div>
}
function StatusPanel(){
  const state=useLoad(()=>api('/status')),d=state.data,ing=d?.ingest
  return <div className="panel padded stack">
    <div className="spread"><h2>运行情况</h2><Btn icon={RefreshCw} onClick={state.refresh}>刷新</Btn></div>
    <Feedback state={state}/>{d&&<>
      <div className="spread"><span>已校验原件</span><b>{fmt(ing.records)} / {fmt(ing.total)} 条记录</b></div>
      <progress className="ingest" value={ing.bytes||0} max={ing.size||1}/><small>去重后已校验 {bytes(ing.bytes)} / {bytes(ing.size)} · 最近核对 {textDate(ing.time,true)} · 异常 {ing.issues||0} 份</small>
      <div className="spread"><span>知识库目录</span><b>{fmt(d.knowledge.sources)} 条</b></div>
      <div className="spread wrap"><span>业务操作 {d.tools} 项</span><b>MCP {d.remote_tools} 项 · 其中课程 {d.courses} 项</b></div>
      <div className="spread wrap"><span>听记索引</span><b>{d.index?.ok===false?'重试中':d.indexing?(d.queue?'待整理 '+d.queue+' 条':'正在写入索引'):d.index?.ok?'已同步':'待核对'}</b></div>
      <div className="spread"><span>后台服务</span><span>{d.service.ok&&Date.now()/1000-d.service.time<300?'运行中':'待核对'}　{textDate(d.service.time,true)}</span></div>
    </>}
  </div>
}
export default function Admin(){
  const {me}=useApp()
  const keys=[['tokens','连接与授权'],['tools','工具注册表'],...(me.admin?[['people','成员权限']]:[]),['audit','调用记录'],...(me.admin?[['status','运行情况']]:[])] as [string,string][]
  const [tab,T]=useState(keys.some(x=>x[0]===param('tab'))?param('tab'):'tokens')
  const tools=useLoad(()=>api('/registry?summary=1'))
  const items=tools.data?.items||[]
  return <div className="admin">
    <div className="heading"><div><h1>MCP 管理</h1><p>各中心共用同一入口。为不同成员和设备选择可用的工具。</p></div>
      <CopyBtn text={endpoint} label="复制按需加载地址"/></div>
    <Tabs items={keys} active={tab} choose={x=>{T(x);changeParams({tab:x})}}/>
    <div className="admin-body">
      <Feedback state={tools}/>
      {tools.data&&(tab==='tokens'?<Tokens tools={items}/>:tab==='tools'?<Registry tools={items}/>:tab==='people'?<Members tools={items}/>:tab==='status'?<StatusPanel/>:<Audit/>)}
    </div>
  </div>
}
