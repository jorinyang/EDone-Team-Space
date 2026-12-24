import {useState} from "react"
import {ArrowRight, Check, Play, Star} from "lucide-react"
import {Btn,call,can,CopyBtn,Empty,External,Feedback,fmt,linkTo,Mono,Obj,publicPath,SearchBox,Sheet,Status,Tabs,useAction,useApp,useDebounce,useTool} from "./lib"

export function ProjectStars({stars}:{stars:number}){
  if(!Number.isInteger(stars))return null
  return <span className="oss-stars" role="img" aria-label={`GitHub Star 数 ${fmt(stars)}`}>
    <Star size={16} aria-hidden="true"/>{fmt(stars)}
  </span>
}

type ProjectImage={src:string,alt:string,source:string}

function ProjectPreview({primary,readme}:{primary:ProjectImage,readme?:ProjectImage}){
  const [showReadme,setShowReadme]=useState(false)
  const [failed,setFailed]=useState(false)
  const image=showReadme&&readme?readme:primary
  return <figure className="oss-preview">
    {failed?<small>配图加载失败，请通过图片来源查看。</small>:
      <a href={image.src} target="_blank" rel="noopener noreferrer" title="查看大图">
        <img key={image.src} loading="lazy" decoding="async" src={image.src} alt={image.alt} onError={()=>setFailed(true)}/>
      </a>}
    <figcaption className="spread wrap">
      <small aria-live="polite">{image.alt}</small>
      <span className="row">
        {readme&&<button type="button" className="link" onClick={()=>{setFailed(false);setShowReadme(!showReadme)}}>
          {showReadme?"返回功能图":"查看 README 配图"}
        </button>}
        <External href={image.source}>图片来源</External>
      </span>
    </figcaption>
  </figure>
}

export function ProjectDetail({id,close}:{id:string,close:()=>void}){
  const source=useTool("oss.get",{id}),r=source.data
  return <Sheet wide title={r?.name||"开源项目"} subtitle="开源项目 · 中文功能说明" onClose={close}>
    <Feedback state={source}/>
    {r&&<article className="stack oss-readme">
      <div className="spread wrap"><span className="row"><ProjectStars stars={r.stars}/><Status tone="blue">{r.category}</Status>{r.topic}</span>
        <CopyBtn text={publicPath('ability',{tab:"oss",oss:id})} label="复制项目卡链接"/></div>
      <div><h2>{r.summary}</h2><p>{r.audience}</p></div>
      {r.image&&<ProjectPreview key={r.image.src} primary={r.image} readme={r.readme_image}/>}
      <section className="suite-section">
        <h3>主要功能</h3>
        {r.features.map((f:string)=><p key={f}><Check size={16}/>{f}</p>)}
      </section>
      <div className="guide-example"><b>可以这样试</b><p>{r.example}</p></div>
      <div><h3>使用前留意</h3><p>{r.note}</p></div>
      <div className="spread wrap"><strong>{r.repo}</strong>
        <div className="row wrap"><External href={r.readme}>查看原版 README</External><External href={r.url}>GitHub 仓库</External></div></div>
      <small>{r.stars_as_of&&`GitHub Star 数统计于 ${r.stars_as_of}。`}依据提交 {r.commit.slice(0,10)} 的 README 整理。试用场景为团队建议，安装和许可请查看原项目。{r.image&&<a className="link" href="/assets/oss/NOTICE.txt" target="_blank" rel="noopener noreferrer">配图署名</a>}</small>
    </article>}
  </Sheet>
}

function Worksheet({suite,task}:{suite:string,task:string}){
  const state=useTool(suite+".guide",{task})
  const r=state.data
  return <div className="stack tight">
    <Feedback state={state}/>
    {r&&<><div className="spread wrap"><h3>{r.title}</h3><CopyBtn text={r.worksheet} label="复制工作单"/></div>
      <small>需要准备</small><p>{r.inputs.join("、")}</p>
      <section className="suite-section">{r.steps.map((x:string)=><p key={x}><ArrowRight size={15}/>{x}</p>)}</section>
      <small>交付内容</small><p>{r.outputs.join("、")}</p>
      <p className="note">{r.check}</p>
      <CopyBtn text={"用 "+suite+".guide 获取 task="+task+" 的工作单。根据我提供的材料完成「"+r.title+"」，先核对输入，缺的逐项向我确认，不对外发送。"} label="复制给 Agent 的指令"/>
    </>}
  </div>
}

function TaskList({r}:{r:Obj}){
  const [q,Q]=useState(""),[task,T]=useState(r.start),[group,G]=useState("")
  const term=useDebounce(q.trim(),180)
  const state=useTool(r.suite+".catalog",{q:term,group})
  const items:Obj[]=state.data?.items||[]
  const active=items.some(i=>i.id===task)?task:items[0]?.id
  return <div className="stack">
    <div className="suite-filter">
      <select aria-label="业务环节" value={group} onChange={e=>{G(e.target.value);T("")}}>
        <option value="">全部环节</option>
        {state.data?.groups.map((g:string)=><option key={g}>{g}</option>)}
      </select>
      <SearchBox value={q} onChange={Q} placeholder="搜索业务问题或旧技能名"/>
    </div>
    <Feedback state={state} empty={!items.length}><Empty title="没有匹配的任务" hint="可以调整业务环节或关键词。"/></Feedback>
    {!!active&&<><select aria-label="选择任务" value={active} onChange={e=>T(e.target.value)}>
      {items.map(v=><option key={v.id} value={v.id}>{v.group} · {v.title}</option>)}</select>
      <Worksheet suite={r.suite} task={active} key={active}/></>}
  </div>
}

const samples:Record<string,Obj>={
  "contest.runsheet":{start:"09:00",works:["A","B"],talk:6,demo:3,questions:2,scoring:1,transition:2},
  "contest.score":{rule_version:"演练版",maximum:10,quorum:1,weights:{"价值":60,"可用性":40},entries:[{work:"样例作品",ballots:[{judge:"J1",scores:{"价值":9,"可用性":8}}]}]},
  "contest.handoff":{stage:"roadshow",items:[{task:"rules",version:"v2",owner:"评审组",confirmed:true,evidence:"赛制确认单"}]},
  "contest.board":{as_of:"2027-01-12",entries:[{entrant:"A",scene:"S1",revision:1,status:"done",owner:"甲组",due:"2027-01-11"}]},
  "catering.quote":{sku:"鲜奶",unit:"盒",price:11,history:[9,10,12]},
  "catering.roster":{shift:"早班",posts:[{role:"前台",required:2,assigned:["A"]}]},
  "catering.menu":{dishes:[{name:"套餐",quantity:10,received:28,food:12,packing:1,extra:2}]},
  "catering.cost":{sku:"样品",quantity:20,price:5,total:100,material:40,processing:20,freight:5,taxes_other:5},
  "catering.campaign":{channel:"团购",orders:100,refunded:10,redeemed:60,net_received:48,unit_cost:25,promotion:180},
  "catering.order":{items:[{sku:"面包",unit:"袋",usable:12,incoming:6,safety:5,demand:40,pack:6}],stock_checked:false,forecast_checked:false}
}

function Calculator({method}:{method:Obj}){
  const initial=JSON.stringify(samples[method.name],null,2)
  const [value,V]=useState(initial),[result,R]=useState<Obj>(),a=useAction()
  return <div className="stack tight">
    <p>{method.description}</p>
    <small>下方为虚构样例。可修改参数再试算，请勿填写凭据或个人隐私。</small>
    <textarea aria-label="试算参数" className="suite-input" spellCheck={false} rows={8} value={value} disabled={a.busy}
      onChange={e=>{V(e.target.value);R(undefined)}}/>
    <div className="row wrap"><Btn disabled={a.busy} onClick={()=>{V(initial);R(undefined)}}>恢复样例</Btn>
      <Btn tone="primary" icon={Play} loading={a.busy} onClick={()=>a.run(async()=>{
        let args
        try{args=JSON.parse(value)}catch{throw Error("请检查 JSON 引号、括号和逗号")}
        return call(method.name,args)
      },R)}>运行试算</Btn></div>
    {result&&<><h3>试算结果</h3><Mono value={result} copy/></>}
  </div>
}

export function Suite({r}:{r:Obj}){
  const {me}=useApp()
  const hasTasks=can(me,r.suite+".catalog")&&can(me,r.suite+".guide")
  const methods=r.methods.filter((m:Obj)=>m.name in samples&&can(me,m.name))
  const [tab,T]=useState(hasTasks?"tasks":"connect")
  const [pick,P]=useState(methods[0]?.name)
  const method=methods.find((v:Obj)=>v.name===pick)
  return <div className="stack">
    <p>{r.description}</p>
    <Tabs active={tab} choose={T} items={[["tasks","工作单",r.count],["try","工具试算"],["connect","接入 MCP"]]}/>
    {tab==="tasks"&&(hasTasks?<TaskList r={r}/>:<Empty title="暂时没有工作单权限"/>)}
    {tab==="try"&&(method?<><select aria-label="试算工具" value={pick} onChange={e=>P(e.target.value)}>
      {methods.map((m:Obj)=><option key={m.name} value={m.name}>{m.name} · {m.description.split("。")[0].slice(0,25)}</option>)}
    </select><Calculator key={pick} method={method}/></>:<Empty title="暂无可用的试算工具"/>)}
    {tab==="connect"&&<>
      <div className="spread wrap"><h3>Streamable HTTP 地址</h3><CopyBtn text={publicPath("ability",{tab:"mcp",connector:r.id})} label="复制套件链接"/></div>
      <Mono value={r.endpoint} copy/>
      <p>在客户端新增远程 MCP，粘贴此地址，使用 OAuth 登录并勾选所需工具。也可新建个人令牌，按套件预选权限，填入客户端的凭据栏。</p>
      <a className="link" href={linkTo("mcp",{tab:"tokens",suite:r.suite})}>管理个人令牌<ArrowRight size={15}/></a>
      <details className="disclosure"><summary>查看不含凭据的 JSON 配置</summary><Mono value={r.config} copy/></details>
      <div className="guide-example"><strong>给 Agent 的示例</strong><p>{r.example}</p><CopyBtn text={r.example} label="复制示例"/></div>
      <p>{r.instructions}</p>
      <section className="stack tight"><h3>包含的工具</h3>{r.methods.map((m:Obj)=>
        <div className="suite-method" key={m.name}><code>{m.name}</code><p>{m.description}</p></div>)}</section>
    </>}
  </div>
}
