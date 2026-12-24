import ComputeAssist from "./ComputeAssist"
import CoImpact from "./CoImpact"
import React,{useCallback,useEffect,useMemo,useRef,useState} from "react"
import TopicList,{AddToTopic,hasTopics} from "./TopicList"
import {List,Waypoints,FileDown} from "lucide-react"
import {useLoad,bytes} from "./lib"
import {ReactFlow,ReactFlowProvider,Panel,Background,Controls,Handle,Position,MarkerType,MiniMap,BackgroundVariant,useEdgesState,useNodesState,useReactFlow,BaseEdge,EdgeLabelRenderer,getBezierPath} from "@xyflow/react"
import type {Node,NodeProps,Edge,EdgeProps,Connection,OnConnect} from "@xyflow/react"
import {Archive,ArrowLeft,ArrowRight,ArrowUpRight,BookOpen,BookMarked,Boxes,Check,ChevronDown,ChevronLeft,ChevronRight,CircleHelp,Cloud,CloudCheck,Clock3,Copy,FileText,GitBranch,Globe2,GripHorizontal,Hand,History,KeyRound,Layers3,Link2,Lock,LockKeyhole,MapPin,Maximize2,MessageCircle,MessageSquare,Mic,Monitor,Network,NotebookPen,Paperclip,PanelLeft,PenLine,Plus,PlusCircle,RefreshCw,Save,Search,Share2,ShieldCheck,Sparkles,Square,StickyNote,Trash2,Unlink,UsersRound,X,ZoomIn} from "lucide-react"
import {api,Btn,call,can,changeParams,cls,CopyBtn,Empty,External,Feedback,Field,formVals,IconBtn,linkTo,Markdown,Mono,Obj,param,publicPath,SearchBox,Sheet,Status,Tabs,textDate,useApp,useAction,useDebounce,useTool,Pager,fmt,errText} from "./lib"
import "@xyflow/react/dist/style.css"
import "./map.css"
type SceneNode=Node<{record:Obj,open:(s:Obj)=>void,focus:(s:Obj)=>void},'session'>
type RefEdge=Edge<{edge:Obj,open:(s:Obj)=>void}>
const Topics=React.lazy(()=>import("./Topics"))
export const kinds:Obj={
  session:['会话',MessageSquare,'indigo','交接目标、决策、约束、失败经验与下一步。'],
  dialog:['对话卡',MessageCircle,'indigo','粘贴与 Agent 的关键对话，或用 MCP 同步。'],
  background:['背景卡',BookOpen,'mint','为任务提供长期背景、范围和标准。'],
  note:['内容卡',StickyNote,'amber','记录想法、要点与检查清单。'],
  material:['素材卡',Paperclip,'violet','上传文件、记录原文片段或安全链接。'],
  minutes:['钉钉听记',Mic,'mint','来自听记专区的团队记录。']
}
const accepts=(r:Obj)=>r.mine&&['session','dialog'].includes(r.kind)
const outdated=(e?:Obj)=>!!e&&e.source_version>e.version
export function CardIcon({kind}:{kind:string}){
  const [,I,color]=kinds[kind]||kinds.session
  return <span className={'card-kind '+color}><I size={16}/></span>
}
const byline=(r:Obj)=>["session","dialog"].includes(r.kind)?r.author+" · "+r.agent:r.author
export function MaterialFile({file}:{file?:Obj}){
  if(!file)return null
  return <aside className="panel padded spread wrap">
    <div className="stack tight"><strong className="literal">{file.filename}</strong><small>{bytes(file.size)} · SHA-256 {file.sha.slice(0,16)}…</small></div>
    {file.url?<a className="btn soft" href={file.url} download><FileDown size={16}/>下载原件</a>:<small>需要素材下载权限</small>}
  </aside>
}
function Card({data,selected}:NodeProps<SceneNode>){
  const r=data.record
  const {me}=useApp()
  return <section className={cls("map-card",selected&&"selected",r.kind==="minutes"&&"mint")}>
    {accepts(r)&&<Handle type="target" id="input" position={Position.Left} title="目标 · 接收上下文"/>}
    <div className="spread card-head">
      <span className="row tight"><CardIcon kind={r.kind}/><small>{kinds[r.kind]?.[0]} · v{r.version}</small></span>
      <span className="row tight" title={r.published?'已向团队公开':'仅本人可见'}>{r.published?<UsersRound size={14}/>:<LockKeyhole size={13}/>}<GripHorizontal size={17}/></span>
    </div>
    <button className="card-content nodrag" onClick={()=>data.open(r)}>
      <strong className="clamp">{r.title}</strong><p className="clamp">{r.preview}</p>
    </button>
    <div className="spread card-footer">
      <small className="truncate">{r.mine&&["session","dialog"].includes(r.kind)?r.agent+' · '+r.device:byline(r)}</small>
      {can(me,'context.attach')&&can(me,'session.get')&&<button className="nodrag" onClick={()=>data.focus(r)} title="选择引用目标"><Link2 size={13}/>关联</button>}
    </div>
    <Handle type="source" id="output" position={Position.Right} title="来源 · 拖向目标卡片"/>
  </section>
}
function Arc(p:EdgeProps<RefEdge>){
  const [path,x,y]=getBezierPath(p)
  const edge=p.data?.edge
  return <><BaseEdge id={p.id} path={path} markerEnd={p.markerEnd} style={p.style} interactionWidth={20}/>
    <EdgeLabelRenderer>
      <button title={outdated(edge)?"查看原引用与新版差异":"检查或剥离此上下文"} aria-label="检查或剥离此上下文" className={cls('arc-label nodrag nopan',!!edge?.ack&&'ack',outdated(edge)&&'outdated')}
        onClick={()=>edge&&p.data?.open(edge)} style={{transform:'translate(-50%, -50%) translate('+x+'px,'+y+'px)'}}>
        {outdated(edge)?<RefreshCw size={13}/>:edge?.ack?<CloudCheck size={13}/>:<Clock3 size={13}/>}{outdated(edge)?'有新版':edge?.ack?'已接收':'待同步'} · v{edge?.version}
      </button>
    </EdgeLabelRenderer></>
}
const nodeTypes={session:Card},edgeTypes={context:Arc}
function Board({close,open,pin}:{close:()=>void,open:(r:Obj)=>void,pin:(r:Obj)=>void}){
  const [query,Q]=useState(""),q=useDebounce(query)
  const {me}=useApp()
  const topics=hasTopics(me)
  const [scope,S]=useState(topics&&param("board")==="topics"?"topics":"team"),[offset,O]=useState(0)
  const data=useTool("session.list",{q,scope:scope==="mine"?"mine":"team",kind:scope==="minutes"?"minutes":null,limit:25,offset},scope!=="topics")
  return <Sheet title="公共会话看板" subtitle="只显示成员主动披露的内容" onClose={close} wide>
    <div className="stack">
      <Tabs items={[["team","团队会话"],...(topics?[["topics","主题画布"] as [string,string]]:[]),["minutes","钉钉听记"],["mine","我的全部会话"]]} active={scope} choose={v=>{S(v);O(0);Q("")}}/>
      {scope==="topics"?<TopicList/>:<>
      <SearchBox value={query} onChange={s=>{Q(s);O(0)}} placeholder="按标题、摘要、来源或发布人查找"/>
      <Feedback state={data} empty={!data.data?.total}>
        <Empty title="还没有匹配的会话" hint="会话由成员主动发布。上传听记会同时出现在知识库与公共看板。" icon={MessageCircle} action={<a className="btn plain" href={linkTo('kb',{tab:'minutes',publish:'1'})}><Mic size={16}/>发布听记</a>}/>
      </Feedback>
      {data.data?.items.map((r:Obj)=><div className="board-entry panel" key={r.id}>
        <div className="spread"><button className="row" onClick={()=>open(r)}><CardIcon kind={r.kind}/><b>{r.title}</b></button>
          <small>v{r.version}</small></div>
        <p className="clamp">{r.preview}</p>
        <div className="spread wrap"><small>{byline(r)} · {textDate(r.updated)}</small><div className="actions">
          <AddToTopic card={r}/>
          <Btn className="sm" onClick={()=>open(r)}>预览</Btn>
          <Btn className="sm" tone="soft" icon={r.pinned?Maximize2:Plus} onClick={()=>pin(r)}>{r.pinned?'定位':'加入画布'}</Btn>
        </div></div>
      </div>)}
      <Pager total={data.data?.total||0} limit={25} offset={offset} onPage={O}/></>}
    </div>
  </Sheet>
}


const captureGuide="用 EDone MCP 的 edone.catalog、edone.describe 核对 session.register 或 session.update 的最新定义。先在本机准备可见消息的 process 审阅稿，填入实际 agent 框架和可分享的设备别名 device。按时间逐条原样保留每条用户输入 user、纠偏 correction、智能体正式答复 assistant 以及执行中用户可见的进展和阶段成果 milestone，保留换行、空格和重复发言。input_count 含纠偏，correction_count、output_count、milestone_count 分别计数，无阶段消息时填 0。可补充约束 constraint、可公开决策依据 decision、错误方向 attempt、失败经验 failure、结果证据 result 和待办 next。摘要不能代替原文。排除内部推理、系统消息、工具调用和机械日志。若看不到原文，列明缺口，不要编造。涉及敏感内容只指出位置，待我核对后再私有上传，不得发布。追加只交本批新增原文和核准的当前版本。上传后用 session.get(view=events) 按 next 读完，核对顺序、原文、计数和来源；session.list 只是目录。"
const eventNames:Record<string,string>={assistant:"智能体输出原文",milestone:"阶段成果原文",result:"结果与证据",user:"用户原话",correction:"用户纠偏",constraint:"约束",decision:"决策与依据",attempt:"放弃的方向",failure:"失败与经验",next:"尚待处理",handoff:"交接说明"}
export function ProcessView({doc,updated}:{doc:Obj,updated:()=>void}){
  const {me,toast}=useApp()
  const [mode,M]=useState(""),[q,Q]=useState(""),[picked,P]=useState<Obj>()
  const a=useAction(),term=q.trim().toLowerCase()
  const rows=doc.events.filter((e:Obj)=>(!mode||mode.split(" ").includes(e.kind))&&(!term||e.text.toLowerCase().includes(term)))
  const sources=new globalThis.Map<number,Obj>((doc.sources||[]).map((s:Obj)=>[s.version,s]))
  const mayFork=doc.mine&&can(me,"session.register")&&can(me,"session.fork")
  return <section aria-label="协作过程" className="process-view">
    <div className="spread wrap"><strong>协作过程</strong><small>{doc.process.total} 条记录 · 用户输入 {doc.process.input_count} 条，含 {doc.process.correction_count} 次纠偏</small></div>
    <small>智能体输出 {doc.process.output_count||0} 条 · 阶段成果 {doc.process.milestone_count||0} 条</small>
    {doc.notice&&<p className="warn">{doc.notice}</p>}
    {doc.record_quality==="partial_or_mixed"&&<p className="note">包含手工记录、分支或来源未记录的内容。请按事件类型区分原文与结果摘要。</p>}
    <div className="process-filters">
      <select value={mode} aria-label="筛选步骤" onChange={e=>M(e.target.value)}>
        <option value="">全部步骤</option><option value="user correction">用户输入</option><option value="correction">只看纠偏</option>
        <option value="assistant">智能体输出原文</option><option value="milestone">阶段成果原文</option><option value="decision constraint">依据与约束</option><option value="attempt failure">试错与经验</option><option value="result next handoff">交付与后续</option>
      </select>
      <input type="search" value={q} placeholder="在本页查找原话或结论" aria-label="在本页查找" onChange={e=>Q(e.target.value)}/>
      <small>本页 {rows.length} 条</small>
    </div>
    {(mode||term)&&<Btn tone="quiet" onClick={()=>{M("");Q("")}}>恢复全部步骤</Btn>}
    {rows.length===0&&<p>这一页没有匹配的步骤。</p>}
    <ol>{rows.map((e:Obj)=><li key={e.seq} data-kind={e.kind}>
      <header><span>{String(e.seq).padStart(2,"0")}</span><strong>{e.label}</strong>{e.offset>0&&<small>接上页</small>}
        {(sources.size>1||doc.origin?.start_seq>1)&&sources.has(e.source_version)&&<small>{sources.get(e.source_version)?.agent} · {sources.get(e.source_version)?.device}</small>}
        {mayFork&&!e.continued&&<button className="fork-at" aria-label={"在第 "+e.seq+" 步建分支"} onClick={()=>P(e)}><GitBranch size={13}/>从此处分支</button>}
      </header>
      <div>{e.text}</div>{e.continued&&<small>下页继续</small>}
    </li>)}</ol>
    {picked&&<Sheet title="从这一步建分支" modal onClose={()=>P(undefined)} footer={<><Btn onClick={()=>P(undefined)}>取消</Btn><Btn loading={a.busy} tone="primary" type="submit" form="fork-origin">建立私有分支</Btn></>}>
      <form id="fork-origin" className="stack" onSubmit={ev=>{
        ev.preventDefault()
        const title=String(formVals(ev.currentTarget).title).trim()
        if(!title)return toast("请填写分支名称","err")
        a.run(()=>call("session.fork",{id:doc.id,version:doc.version,sha:doc.sha,through:picked.seq,title}),()=>{toast("私有分支已保存到画布");updated()})
      }}>
        <p>复制第 {doc.version} 版从开头到第 {picked.seq} 步的完整内容，包括筛选时隐藏的步骤。原会话不变。分支仅自己可见，关联需重新确认。</p>
        <blockquote>{picked.label}　{picked.text.slice(0,160)}{picked.text.length>160?"…":""}</blockquote>
        <Field label="分支名称"><input required name="title" maxLength={140} defaultValue={doc.title.slice(0,110)+" · 第 "+picked.seq+" 步分支"}/></Field>
      </form>
    </Sheet>}
  </section>
}
async function revisionText(id:string,version:number){
  let offset=0,body="",sha=""
  for(let n=0;n<33;n++){
    const page=await call("session.get",{id,version,offset,limit:160000})
    if((sha&&sha!==page.sha)||version!==page.version||page.id!==id)throw Error("来源版本已变化，请重新核对。")
    sha=page.sha
    body+=page.body
    if(page.next==null)return {...page,body}
    if(page.next<=offset)break
    offset=page.next
  }
  throw Error("未获取完整版本，暂时无法切换。")
}
function RevisionReview({edge,done}:{edge:Obj,done:()=>void}){
  const {me,toast}=useApp()
  const [show,S]=useState(false),[approved,A]=useState(false)
  const before=useLoad(()=>revisionText(edge.src,edge.version),[edge.src,edge.version],show)
  const after=useLoad(()=>revisionText(edge.src,edge.source_version),[edge.src,edge.source_version],show)
  const action=useAction()
  return <section className="panel padded stack tight">
    <strong>来源已更新到 v{edge.source_version}</strong>
    <small>当前引用保留 v{edge.version}。切换后旧引用会被剥离，目标 Agent 需重新同步。</small>
    {!show?<Btn icon={History} onClick={()=>S(true)}>核对两个版本</Btn>:<>
      <Feedback state={before}/><Feedback state={after}/>
      {before.data&&after.data&&<>
        <div className="version-compare">{[before.data,after.data].map((r,i)=><article key={i}>
          <small>{i?'最新':'引用中'} · v{r.version} · {fmt(r.length)} 字</small><b>{r.title}</b>
          <pre className="literal" tabIndex={0}>{r.body}</pre>
        </article>)}</div>
        {can(me,'context.attach')&&<><label className="check"><input type="checkbox" checked={approved} onChange={e=>A(e.target.checked)}/>
          确认将目标会话的引用切换到第 {edge.source_version} 版。</label>
          <Btn tone="primary" disabled={!approved||before.data.next!=null||after.data.next!=null} loading={action.busy} onClick={()=>action.run(
            ()=>call("context.attach",{source:edge.src,target:edge.dst,version:edge.source_version,replaces:edge.id}),
            ()=>{toast("已切换版本，等待目标重新同步");done()})}>确认切换版本</Btn></>}
      </>}
    </>}
  </section>
}
export function Connect({data,nodes,close,done}:{data:Obj,nodes:SceneNode[],close:()=>void,done:()=>void}){
  const [target,T]=useState(data.dst||"")
  const action=useAction(),{toast,me}=useApp()
  const from=data.record||nodes.find(n=>n.id===data.src)?.data.record
  const dest=nodes.find(n=>n.id===target)?.data.record
  const [agreed,A]=useState(false)
  const source=useTool('session.get',{id:from?.id,version:from?.version,limit:2400},!!from&&!data.edge)
  const targets=nodes.filter(n=>accepts(n.data.record)&&n.id!==from?.id)
  if(data.edge)return <Sheet title="检查上下文引用" subtitle={data.edge.ack?"Agent 已回执":"等待目标会话拉取"} onClose={close} wide={outdated(data.edge)} modal>
    <div className="stack">
      <b>{data.edge.title||from?.title||data.src}　→　{data.edge.target_title||dest?.title||target}</b>
      <p>引用第 {data.edge.version} 版，建立于 {textDate(data.edge.created,true)}。</p>
      {outdated(data.edge)&&can(me,"session.get")&&<RevisionReview edge={data.edge} done={done}/>}
      <Mono value={{target,edge:data.edge.id}} copy/>
      {can(me,"memory.index")&&<a href={linkTo("work",{tab:"memory",ref:data.edge.id})}>打开文件目录，按段读取</a>}
      <p className="warn">剥离后立即停权，接收端收到移除指令。可在文件记忆中核对逐端回执。已导出的副本和模型历史无法保证删除。</p>
      <div className="actions end"><Btn onClick={close}>返回</Btn>{can(me,'context.detach')&&<Btn tone="danger" icon={Unlink} loading={action.busy} onClick={()=>action.run(
        ()=>call("context.detach",{id:data.edge.id}),()=>{toast("已剥离，目标会话下次同步将收到通知");done()})}>确认剥离</Btn>}</div>
    </div>
  </Sheet>
  return <Sheet title="关联到目标会话" subtitle="核对来源及版本后再连接" modal wide onClose={close}>
    <div className="stack">
      <div className="spread"><h3>{from?.title}</h3><Status tone="blue">v{from?.version}</Status></div>
      <Feedback state={source}/>
      {source.data&&<div className="attach-preview"><Markdown text={source.data.body}/>{source.data.next&&<small>预览前 2,400 字 · 全文 {fmt(source.data.length)} 字</small>}</div>}
      {targets.length>0?<Field label="接收引用的目标会话">
        <select value={target} onChange={e=>{A(false);T(e.target.value)}}><option value="">选择自己的会话或对话卡</option>
          {targets.map(n=><option key={n.id} value={n.id}>{n.data.record.title} · {n.data.record.agent}</option>)}</select>
      </Field>:<p className="note">画布上还没有其他可接收的会话。先创建一个会话或从我的全部会话中加入。</p>}
      <p className="note">连线固定当前版本。目标 Agent 先检查窗口余量，再同步引用。容量不足时用本机桥接压缩并复检。后续版本不会自动覆盖。</p>
      <label className="check"><input type="checkbox" checked={agreed} onChange={e=>A(e.target.checked)}/>确认向所选目标提供这份交接全文，并把它作为参考资料。</label>
      <div className="actions end"><Btn onClick={close}>取消</Btn>
        <Btn tone="primary" icon={Link2} disabled={!agreed||!target||!source.data||source.loading} loading={action.busy} onClick={()=>action.run(
          ()=>call("context.attach",{source:from.id,target,version:from.version}),
          ()=>{toast('引用已建立，等待目标 Agent 拉取');done()})}>确认关联</Btn>
      </div>
    </div>
  </Sheet>
}
function MemoryPad({close}:{close:()=>void}){
  const {toast}=useApp(),a=useAction()
  const [draft,D]=useState<Obj>(),[q,Q]=useState("")
  const list=useTool("memory.list",{q:useDebounce(q)})
  return <Sheet title="个人记忆" subtitle="仅自己可读的 Markdown 文件" onClose={close} wide>
    {draft?<form className="stack" onSubmit={e=>{e.preventDefault()
      const f=formVals(e.currentTarget)
      a.run(()=>call('memory.save',{...f,...draft?.id?{id:draft.id,version:draft.version,session_id:draft.session}: {}}),()=>{list.refresh();D(undefined);toast("记忆已保存")})
    }}>
      <Field label="标题"><input name="title" required maxLength={140} defaultValue={draft.title}/></Field>
      <Field label="经验或约束"><textarea rows={15} name="body" required maxLength={160000} defaultValue={draft.body}/></Field>
      <div className="actions end"><Btn onClick={()=>D(undefined)}>返回</Btn><Btn type="submit" loading={a.busy} tone="primary">保存记忆</Btn></div>
    </form>:<div className="stack">
      <div className="row"><SearchBox value={q} onChange={Q} placeholder="查找记忆"/><Btn icon={Plus} tone="primary" onClick={()=>D({})}>记录</Btn></div>
      <Feedback state={list} empty={!list.data?.items.length}><Empty title="还没有个人记忆" hint="把容易丢失的约束、失败原因或解决步骤保存成文件。"/></Feedback>
      {list.data?.items.map((r:Obj)=><button key={r.id} className="spread panel padded" onClick={()=>a.run(()=>call('memory.read',{id:r.id}),D)}>
        <strong>{r.title}</strong><small>{textDate(r.updated)} · v{r.version}</small></button>)}
    </div>}
  </Sheet>
}
async function materialDraft(doc:string,example:string,part:number,offset:number){
  if(!/^[a-zA-Z0-9_-]{1,100}$/.test(example||doc)||doc.startsWith('m_')||(doc&&example))throw new Error('请从案例库或资料详情选择素材。听记通过公共看板引用。')
  if(example){
    const r=await call("case.read",{id:example})
    if(r.origin==="converted"&&!r.team_version)throw new Error("此案例尚未发布，请复核团队版本后再摘录。")
    return {kind:"material",title:([r.company,r.title].filter(Boolean).join(' · ')).slice(0,140),agent:"EDone案例库",
      body:['来源 · '+[r.company,r.title].filter(Boolean).join(' / ')+'（'+r.kind+'）'+(r.team_version?' · 第 '+r.team_version+' 版':''),publicPath("case",{case:example}),'引用范围\n'+r.boundary,
        '业务任务\n'+r.summary,'案例摘录\n'+r.body].join('\n\n')}
  }
  const r=await call("kb.read",{id:doc,part,offset,limit:16000})
  if(r.restricted||r.type!=="doc"||!r.parts?.length)throw new Error('此资料没有可摘录的公开正文。')
  const source=publicPath('kb',{doc,part,offset})
  const text=r.parts.map((p:Obj)=>'### '+p.label+(p.offset?'（续）':'')+'\n\n'+p.content).join('\n\n')
  return {kind:'material',title:('摘录 · '+r.name).slice(0,140),agent:'EDone知识库',
    body:['来源 · 《'+r.name+'》 / '+r.path,source,'资料类型 · '+r.quality+'。仅供团队内部参考，引用前核对原件。',text,
      r.next?'以上为当前阅读片段，后文请返回出处继续查看。':''].filter(Boolean).join('\n\n')}
}
export async function allCards(){
  const first=await call("canvas.graph")
  if(first.total<=first.items.length)return first
  const cards=new globalThis.Map<string,Obj>(first.items.map((item:Obj)=>[item.id,item]))
  for(let offset=first.items.length;offset<first.total;){
    const page=await call("canvas.graph",{offset})
    if(!page.items.length)break
    for(const item of page.items)cards.set(item.id,item)
    offset+=page.items.length
  }
  return {...first,items:[...cards.values()]}
}
function Surface(){
  const {me,toast}=useApp(),flow=useReactFlow<SceneNode,RefEdge>()
  const graph=useLoad(allCards)
  const [nodes,setNodes,nodeChanges]=useNodesState<SceneNode>([])
  const [edges,setEdges,edgeChanges]=useEdgesState<RefEdge>([])
  const [record,R]=useState<Obj>(),[connect,L]=useState<Obj>(),[composer,C]=useState<Obj>(),[memory,M]=useState(false)
  const [board,B]=useState(!!param('board')),[help,H]=useState(false)
  const [outline,O]=useState(false),[search,Q]=useState("")
  const [list,V]=useState(()=>param("view")==="list"||(!param("view")&&window.matchMedia("(max-width: 720px)").matches))
  const [find,J]=useState("")
  function mode(next:boolean){O(false);V(next);changeParams({view:next?'list':'canvas'})}
  const [moving,S]=useState(false)
  const [placing,Z]=useState(false)
  const req=useRef(0),first=useRef(true),overlay=useRef<any>(null)
  const [unlisted,U]=useState<Obj>()
  const [theme,D]=useState<"light"|"dark">((localStorage.getItem("edone-canvas")==="dark")?"dark":"light")
  const [screenFit,F]=useState(0)
  const selectedId=useRef(param('session'))
  const {run,busy}=useAction()
  function open(r:Obj){R(r);B(false);changeParams({session:r.id,board:''})}
  function inspect(e:Obj){L({src:e.src,dst:e.dst,edge:e})}
  function link(s:Obj){L({record:s,src:s.id});R(undefined)}
  function close(){R(undefined);changeParams({session:'',board:''})}
  function refresh(){close();graph.refresh()}
  useEffect(()=>{
    const doc=param("from_doc"),example=param("from_case")
    if(doc||example){
      const part=Number(param('part')||1),offset=Number(param('offset')||0)
      changeParams({from_doc:'',from_case:'',part:'',offset:'',new:''})
      if(can(me,'session.register')&&can(me,'canvas.place')){
        run(()=>materialDraft(doc,example,part,offset),draft=>C({draft}))
      }else toast("当前账号不能添加素材卡","err")
    }else if(param('new')){C({});changeParams({new:''})}
    const timer=window.setInterval(()=>{if(!document.hidden&&!document.querySelector('dialog[open]')&&!req.current)graph.refresh()},35000)
    return()=>clearInterval(timer)
  },[])
  useEffect(()=>{
    if(!graph.data||req.current)return
    const rows:Obj[]=graph.data.items,rels:Obj[]=graph.data.links
    const ids=new Set(rows.map(x=>x.id))
    const view:SceneNode[]=rows.map((r:Obj,i:number)=>{
      const pos={x:r.x===null?(i%3)*364:r.x,y:r.y===null?Math.floor(i/3)*272:r.y}
      return {id:r.id,type:'session',position:pos,data:{record:r,open,focus:link},ariaLabel:r.title,dragHandle:'.card-head'}
    })
    const paths:RefEdge[]=rels.filter(e=>ids.has(e.src)&&ids.has(e.dst)).map(e=>({
      id:e.id,source:e.src,target:e.dst,type:"context",sourceHandle:"output",targetHandle:"input",data:{edge:e,open:inspect},
      markerEnd:{type:MarkerType.ArrowClosed,color:e.ack?'#13836a':'#4673d0',width:17,height:17},
      style:{stroke:e.ack?'#13836a':'#4673d0',strokeWidth:2.2}
    }))
    rows.forEach(r=>{if(r.parent&&ids.has(r.parent))paths.push({id:'branch-'+r.id,source:r.parent,target:r.id,type:'smoothstep',
      label:'分支',style:{stroke:'#8d9ab1',strokeWidth:1.4,strokeDasharray:'5 5'},labelStyle:{fontSize:12},labelBgPadding:[6,5]})})
    setNodes(view);setEdges(paths)
    if(first.current&&selectedId.current&&!record){
      const id=selectedId.current
      const card=rows.find(x=>x.id===id)
      if(card)open(card)
      else call("session.get",{id,limit:1}).then(r=>U({...r,pinned:false})).catch(()=>toast("该会话未公开或已撤回","err"))
    }
    if(first.current||screenFit>0){
      setTimeout(()=>flow.fitView({padding:.23,maxZoom:1,duration:180}),130)
      F(0)
    }
    first.current=false
  },[graph.data])
  function locate(id:string){
    if(list)mode(false)
    const n=flow.getNode(id)
    if(n)flow.setCenter(n.position.x+140,n.position.y+100,{zoom:.98,duration:220})
    O(false)
  }
  function free():{x:number,y:number}{
    const taken=flow.getNodes()
    for(let ix=0;ix<=taken.length*4+3;ix++){
      const x=(ix%3)*364,y=Math.floor(ix/3)*272
      if(!taken.some(n=>Math.abs(n.position.x-x)<290&&Math.abs(n.position.y-y)<220))return {x,y}
    }
    return {x:0,y:100}
  }
  async function place(r:Obj,manual?:{x:number,y:number}){
    B(false);U(undefined);changeParams({board:'',session:''})
    if(nodes.some(n=>n.id===r.id)){locate(r.id);return}
    const pos=manual||free()
    Z(true)
    try{
      await call("canvas.place",{id:r.id,...pos})
      graph.refresh()
      setTimeout(()=>flow.setCenter(pos.x+135,pos.y+96,{zoom:.93,duration:280}),200)
    }catch(e){toast(errText(e),'err')}
    finally{Z(false)}
  }
  async function persist(n:SceneNode){
    ++req.current;S(true)
    try{await call('canvas.place',{id:n.id,x:n.position.x,y:n.position.y})}
    catch(e){toast(errText(e),'err');graph.refresh()}
    finally{req.current--;S(!!req.current)}
  }
  function beginConnect(v:Connection){
    if(v.source===v.target){toast("来源和目标不能相同","err");return}
    L({src:v.source,dst:v.target})
  }
  const activeLinks=graph.data?.links as Obj[]||[]
  const visibleCards=nodes.map(n=>n.data.record)
  const edgeName=(id:string)=>visibleCards.find(n=>n.id===id)?.title||'已收起的卡片'
  const filtered=visibleCards.filter(r=>(r.title+' '+r.preview+' '+r.agent+' '+r.device+' '+r.author).toLowerCase().includes(find.trim().toLowerCase()))
  const add=()=>C({})
  return <div className={cls("map",theme==="dark"&&"map-night")}>
    <div className="map-toolbar spread">
      <div className="row"><IconBtn title={list?'切换到画布':'切换到列表'} icon={list?Waypoints:List} onClick={()=>mode(!list)}/>
        <div className="map-label"><h2>{list?'我的卡片':'我的画布'}</h2><small className="desktop">{nodes.length} 张卡片 · {activeLinks.length} 条引用</small></div>
        <span className="save-state desktop" aria-live="polite">{moving||placing?<><Cloud size={14}/> 保存中</>:graph.error?'同步失败':<><CloudCheck size={15}/> 云端</>}</span>
      </div>
      <div className="actions">
        {!list&&<IconBtn title="定位卡片" className="desktop" icon={PanelLeft} onClick={()=>O(!outline)}/>}
        <IconBtn title="刷新会话和回执" icon={RefreshCw} onClick={graph.refresh}/>
        {can(me,"memory.list")&&<IconBtn title="个人记忆" icon={BookMarked} className="desktop" onClick={()=>M(true)}/>}
        <IconBtn title="画布使用方法" className="desktop" icon={CircleHelp} onClick={()=>H(true)}/>
        {hasTopics(me)&&<Btn className="desktop topic-open" icon={Layers3} onClick={()=>{changeParams({board:"topics"});B(true)}}>主题画布</Btn>}
        <Btn icon={UsersRound} onClick={()=>{changeParams({board:"team"});B(true)}}><span className="desktop">公共会话看板</span><span className="mobile">看板</span></Btn>
        {can(me,'session.register')&&<Btn icon={Plus} onClick={add} tone="primary"><span className="desktop">添加卡片</span><span className="mobile">添加</span></Btn>}
      </div>
    </div>
    {list&&nodes.length>0&&<div className="readable-map">
      <div className="stack tight">
        <SearchBox placeholder="搜索卡片、设备或作者" value={find} onChange={J}/>
        <div className="spread wrap"><small>{filtered.length} 张卡片 · {activeLinks.length} 条引用</small>
          <div className="row">{can(me,'memory.list')&&<button className="link" onClick={()=>M(true)}>个人记忆</button>}
          <button className="link" onClick={()=>mode(false)}>切到画布<Waypoints size={14}/></button></div>
        </div>
      </div>
      {!filtered.length&&<Empty title="没有匹配的卡片" action={<Btn onClick={()=>J('')}>清空搜索</Btn>}/>}
      <div className="list-cards">{filtered.map(r=>{
        const incoming=activeLinks.filter(e=>e.dst===r.id)
        const outgoing=activeLinks.filter(e=>e.src===r.id)
        return <section className="panel readable-card" key={r.id}>
          <button className="readable-title" onClick={()=>open(r)}>
            <div className="spread"><span className="row tight"><CardIcon kind={r.kind}/><small>{kinds[r.kind][0]} · v{r.version}</small></span>
              <small className="row tight">{r.published?<UsersRound size={14}/>:<LockKeyhole size={13}/>}{r.published?'团队':'私有'}</small></div>
            <h3>{r.title}</h3><p className="clamp">{r.preview}</p>
          </button>
          {r.parent&&<small className="row"><GitBranch size={13}/>分支 · {edgeName(r.parent)}</small>}
          {[...incoming,...outgoing].map(e=><button key={e.id} className="connection-row" onClick={()=>inspect(e)}>
            <Link2 size={14}/><span className="truncate">{e.src===r.id?'提供给 '+edgeName(e.dst):'来自 '+edgeName(e.src)}</span>
            <Status tone={outdated(e)?'amber':e.ack?'green':'blue'}>{outdated(e)?'有新版 · v'+e.version:e.ack?'已回执':'待同步'}</Status><ChevronRight size={14}/>
          </button>)}
          <div className="spread"><small className="truncate">{r.mine?r.agent+' · '+r.device:r.author}</small>
            <div className="row"><IconBtn title="在画布定位" icon={MapPin} onClick={()=>locate(r.id)}/>
            {can(me,'context.attach')&&<Btn className="sm" tone="soft" icon={Link2} onClick={()=>link(r)}>关联</Btn>}</div></div>
        </section>
      })}</div>
      <button className="link" onClick={()=>H(true)}>如何接入我的 Agent<ArrowRight size={14}/></button>
    </div>}
    <div className={cls("canvas-shell",list&&!!nodes.length&&"canvas-parked")} inert={list&&!!nodes.length}>
      <ReactFlow<SceneNode,RefEdge> nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
        onNodesChange={nodeChanges} onEdgesChange={edgeChanges} onConnect={beginConnect} onNodeDragStop={(_,n)=>persist(n)}
        onNodeDoubleClick={(_,n)=>open(n.data.record)} onEdgeClick={(_,e)=>{if(e.data?.edge)inspect(e.data.edge)}}
        deleteKeyCode={null} selectionKeyCode={null} nodesDraggable={can(me,"canvas.place")} nodesConnectable={can(me,"context.attach")}
        minZoom={.18} maxZoom={1.65} colorMode={theme} proOptions={{hideAttribution:false}}
        fitView fitViewOptions={{maxZoom:1,padding:.2}}>
        <Background variant={BackgroundVariant.Dots} gap={22} size={1.15} color={theme==='light'?"#bdcce4":"#44577c"}/>
        <Controls showInteractive={false} position="bottom-left"/>
        {nodes.length>3&&<MiniMap zoomable pannable position="bottom-right" className="desktop" nodeColor="#739be7"/>}
      </ReactFlow>
      {!nodes.length&&<div className="canvas-empty">
        <Feedback state={graph} empty={!graph.loading}>
          <div className="empty-sketch"><div><BookOpen size={23}/></div><span/><div><MessageSquare size={23}/></div></div>
          <h2>从一份交接开始</h2>
          <p>添加会话或背景卡，从来源右侧拖线到目标会话左侧。团队分享的听记也能放进画布。</p>
          <div className="actions">{can(me,'session.register')&&<Btn icon={Plus} tone="primary" onClick={add}>新建卡片</Btn>}<Btn icon={UsersRound} onClick={()=>B(true)}>浏览看板</Btn></div>
          <button className="link" onClick={()=>H(true)}>如何接入我的 Agent<ArrowRight size={14}/></button>
        </Feedback>
      </div>}
      <div className="canvas-switch"><button onClick={()=>{const v=theme==="light"?"dark":"light";D(v);localStorage.setItem("edone-canvas",v)}}>{theme==='light'?'深色画布':'浅色画布'}</button><button onClick={()=>H(true)}>操作指南</button></div>
      {outline&&<div className="outline panel stack tight">
        <div className="spread"><b>画布卡片</b><IconBtn title="收起列表" icon={X} onClick={()=>O(false)}/></div>
        <SearchBox placeholder="按标题定位" value={search} onChange={Q}/>
        <div className="outline-items">{nodes.filter(n=>n.data.record.title.includes(search)).map(n=><button key={n.id} onClick={()=>locate(n.id)} className="row"><CardIcon kind={n.data.record.kind}/><span className="truncate">{n.data.record.title}</span></button>)}</div>
        {can(me,'memory.list')&&<button className="link" onClick={()=>M(true)}><BookMarked size={15}/>个人记忆</button>}
        {activeLinks.length>0&&<><b>已建立的引用</b><div className="outline-items">{activeLinks.map(e=><button key={e.id} onClick={()=>inspect(e)} className="row"><Link2 size={14}/><span className="truncate">{nodes.find(n=>n.id===e.src)?.data.record.title||'已收起'} → {nodes.find(n=>n.id===e.dst)?.data.record.title||'已收起'}</span></button>)}</div></>}
      </div>}
    </div>
    {board&&<Board close={()=>{B(false);changeParams({board:''})}} pin={place} open={s=>{if(nodes.some(n=>n.id===s.id))open(s);else{B(false);U(s)}}}/>}
    {unlisted&&<Sheet title={unlisted.title} subtitle="可见会话 · 尚未放入画布" onClose={()=>{U(undefined);close()}} modal>
      <div className="stack"><p className="literal">{unlisted.preview}</p>
      <div className="actions end"><Btn onClick={()=>{open(unlisted);U(undefined)}}>阅读全文</Btn><Btn tone="primary" icon={Plus} onClick={()=>place(unlisted)}>加入画布</Btn></div></div>
    </Sheet>}
    {record&&<Detail key={record.id} r={record} close={close} updated={refresh} link={link} branch={s=>{close();C({parent:s})}} hide={r=>run(
        ()=>call('canvas.place',{id:r.id,x:r.x||0,y:r.y||0,hidden:true}),()=>{toast("已收起，已有引用保持有效");refresh()})}/>}
    {composer&&<Composer parent={composer.parent} draft={composer.draft} close={()=>C(undefined)} saved={r=>{C(undefined);graph.refresh();if(!list)setTimeout(()=>locate(r.id),450);toast("已保存到个人画布")}}/>}
    {connect&&<Connect data={connect} nodes={nodes} close={()=>L(undefined)} done={()=>{L(undefined);refresh()}}/>}
    {memory&&<MemoryPad close={()=>M(false)}/>}
    {help&&<Sheet title="连接会话与 Agent" onClose={()=>H(false)}>
      <div className="stack guide">
        <section><h3>1. 选择要披露的内容</h3><p>请原会话逐条整理用户原话和纠偏，补充公开的决策依据、失败经验和结果。核对后先保存为私有版本。</p><CopyBtn label="复制协作记录指令" text={captureGuide}/></section>
        <section><h3>2. 连线或选择「关联」</h3><p>左侧圆点接收引用，右侧圆点提供引用。连线也可跨框架和设备，目标必须是自己的会话或对话卡。虚线只表示分支关系。</p></section>
        <section><h3>3. 在目标 Agent 中同步</h3><p>指定目标编号，每轮用宿主实测的窗口总量和已用量做预检。本机 edone.sync 会在容量不足时压缩引用并复检。保留的用户输入和纠偏仍放不下时，先在宿主压缩当前会话再试。</p><p>蓝线表示待接收，绿线代表已有回执。引用不代表授权。</p><a className="link" href={linkTo("mcp",{tab:"tokens"})}>连接我的 Agent<ArrowRight size={15}/></a></section>
        <section><h3>4. 剥离与归档</h3><p>点击连线检查版本或剥离引用。剥离不会删除已读的模型历史，请在新一轮忽略标记的引用。仅收起卡片不会停止同步。</p></section>
      </div>
    </Sheet>}
  </div>
}
export default function Map(){
  const {me}=useApp()
  return <ReactFlowProvider>{param("topic")&&hasTopics(me)?<React.Suspense fallback={<div className="loading">正在打开主题画布</div>}><Topics/></React.Suspense>:<Surface/>}</ReactFlowProvider>
}

export function contextText(v:Obj):string{
  return v.events?v.events.map((e:Obj)=>e.label+' · '+e.text).join('\n\n'):v.body||''
}
export function Composer({session:r,parent,draft,close,saved}:{session?:Obj,parent?:Obj,draft?:Obj,close:()=>void,saved:(s:Obj)=>void}){
  const [kind,K]=useState(r?.kind||draft?.kind||"session"),a=useAction()
  const [empty,blank]=useState(!(r?.body||draft?.body))
  const [structured,enable]=useState(!!r?.process)
  const history=structured&&(kind==="session"||kind==="dialog")
  const input=useRef<HTMLTextAreaElement>(null)
  const {toast,me}=useApp()
  const [attachment,FilePick]=useState<File>()
  const [reading,loading]=useState(false)
  const template=['## 目标与验收条件','## 已确认的事实与来源','## 已作决定及原因','## 必须遵守的约束','## 已试方法与失败原因','## 待确认事项','## 下一步与负责人'].join('\n\n\n')+'\n'
  function insertBody(text:string){
    const el=input.current
    if(!el||el.value)return
    el.value=text;blank(!text);el.focus();el.setSelectionRange(text.indexOf('\n')+1,text.indexOf('\n')+1)
  }
  async function loadBody(file?:File){
    if(!file||reading)return
    if(file.size>640000){toast('请精简为 16 万字以内的交接稿','err');return}
    loading(true)
    try{
      const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())
      if(!text.trim()||text.includes('\0')||text.length>160000)throw Error()
      insertBody(text)
    }catch{toast("请导入 UTF-8 编码的有效 TXT 或 Markdown，最多 16 万字","err")}
    finally{loading(false)}
  }
  const submit=(e:React.FormEvent<HTMLFormElement>)=>{
    e.preventDefault()
    const f=formVals(e.currentTarget)
    if(f.body.trim()===template.trim()){toast("请补充交接内容后再保存","err");return}
    const entry=r?f.event:"user"
    const payload=history?{process:{input_count:["user","correction"].includes(entry)?1:0,correction_count:entry==="correction"?1:0,events:[{kind:entry,text:f.body}]}}:{body:f.body}
    const args={title:f.title,...payload,...r?{id:r.id,version:r.version}:{kind,agent:f.agent||"EDone",device:f.device||"Web",...(parent?{parent:parent.id}:{})}}
    a.run(async()=>{
      if(!r&&kind==="material"&&attachment){
        if(!attachment.size||attachment.size>16*1024*1024)throw Error("请使用非空且不超过 16 MiB 的原件")
        const bytes=new Uint8Array(await attachment.arrayBuffer())
        let raw=""
        for(let j=0;j<bytes.length;j+=16384)raw+=String.fromCharCode(...bytes.subarray(j,j+16384))
        return call("material.upload",{title:f.title,body:f.body,filename:attachment.name,data_base64:btoa(raw),agent:f.agent||"文件素材",device:f.device||"Web"})
      }
      return call(r?"session.update":"session.register",r?{...args,agent:r.agent,device:r.device}:args)
    },saved)
  }
  return <Sheet title={r?"更新交接稿":parent?"创建分支会话":draft?"核对素材摘录":"添加会话或卡片"} subtitle={parent?'从「'+parent.title+'」分支':'默认仅本人可见'} onClose={close} wide>
    <form onSubmit={submit} className="stack">
      {draft&&<p className="note">已带入出处和当前阅读片段。请只保留必要内容，核对引用范围。保存后为独立的个人副本，源资料改动不会自动更新这张卡。</p>}
      {!r&&<div className="kind-select">{Object.entries(kinds).filter(([k])=>k!=="minutes").map(([k,p])=>
        <button key={k} className={cls(kind===k&&'selected')} type="button" onClick={()=>{K(k);if(k!=="material")FilePick(undefined);if(!r&&!draft&&k==="dialog"&&!input.current?.value)enable(true)}}><CardIcon kind={k}/>{p[0]}</button>)}</div>}
      <Field label="标题"><input autoFocus name="title" required defaultValue={r?.title||draft?.title} placeholder="用一句话概括这次任务" maxLength={140}/></Field>
      {!r&&<div className="cols-2">
        <Field label="Agent 或框架"><input name="agent" defaultValue={parent?.agent||draft?.agent||"EDone"} maxLength={100} list="frameworks"/><datalist id="frameworks">{['Codex','Claude Code','千问办公','Hermes','WorkBuddy','OpenClaw','DeepSeek Harness','Cursor','EDone'].map(x=><option key={x}>{x}</option>)}</datalist></Field>
        <Field label="设备"><input name="device" defaultValue={parent?.device||"Web"} maxLength={100}/></Field>
      </div>}
      {!r&&kind==="material"&&!draft&&can(me,"material.upload")&&<div className="note stack tight">
        <Field label="附上文件原件（可选）" hint="16 MiB 以内，支持 PDF、DOCX、XLSX、PPTX、JPG、PNG、MD、TXT 和 CSV。附件与本卡一同披露。更换原件请另建素材卡。">
          <input type="file" accept=".pdf,.docx,.xlsx,.pptx,.jpg,.jpeg,.png,.md,.txt,.csv" onChange={e=>FilePick(e.target.files?.[0])}/>
        </Field>
        {attachment&&<><small>{attachment.name} · {bytes(attachment.size)}</small><label className="check"><input type="checkbox" required/>已核对原件和隐藏批注，不含密钥与未授权信息</label></>}
      </div>}
      {!r&&!draft&&(kind==="session"||kind==="dialog")&&<div className="spread wrap">
        <label className="check"><input type="checkbox" checked={structured} onChange={e=>enable(e.target.checked)}/>按时间记录协作过程</label>
        <CopyBtn label="复制协作记录指令" text={captureGuide}/>
      </div>}
      {history&&r&&<><p className="note">已保留 {r.process.total} 条历史记录。本次将追加一条，新版本仅自己可见。</p>
        <Field label="追加记录类型"><select name="event">{Object.entries(eventNames).map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field>
      </>}
      {!history&&!r&&!draft&&<div className="actions">
        {empty&&<><Btn className="sm" icon={NotebookPen} disabled={reading} onClick={()=>insertBody(template)}>填入交接提纲</Btn>
        <label className="btn sm import-file"><Paperclip size={14}/>导入 MD 或 TXT<input aria-label="导入交接稿" disabled={reading} type="file" accept=".md,.txt" onChange={e=>{const file=e.target.files?.[0];e.target.value='';loadBody(file)}}/></label></>}
        <CopyBtn label="复制给来源 Agent" text={'请只整理当前任务的交接稿，保留业务要点和必要证据。所有未核实事项都标注待确认，隐去敏感身份和凭证。请先让我核对，不要自行上传或发布。\n\n'+template}/>
      </div>}
      <Field label={history?(r?"新增内容":"第一条用户原话"):"交接内容 · Markdown"} hint={history?"逐字保留用户发言。请勿提交密钥、未授权原文或内部推理。":"仅提交需要引用的内容，省略密钥、个人敏感信息和未授权原文。"}>
        <textarea name="body" rows={history?7:12} ref={input} readOnly={reading} onChange={e=>blank(!e.target.value)} defaultValue={r?.body??draft?.body} required maxLength={160000} placeholder={history?(r?"只填写本次新增内容":"按原文输入，后续可追加纠偏、依据、失败尝试和结果"):kinds[kind]?.[3]+'\n\n目标\n\n已确认的事实和决定\n\n约束与踩坑记录\n\n材料和下一步'}/>
      </Field>
      {!history&&can(me,'session.register')&&<div className="actions">
        <ComputeAssist feature="organize" label="整理交接稿" text={()=>input.current?.value||''} disabled={reading||empty}
          applyLabel="追加到草稿" apply={value=>{
            const field=input.current
            if(field){field.value=[field.value,value].filter(Boolean).join('\n\n');blank(false)}
          }}/>
        <small>保留已有文字，核对后再保存。</small>
      </div>}
      {r?.published&&<p className="note">当前已公开第 {r.published} 版。本次修改保存为私有新版，需另行确认才会更新看板。</p>}
      {parent&&<p className="note">保留分支关系。原会话内容需要另行连线后才能进入引用清单。</p>}
      <div className="actions"><Btn onClick={close}>取消</Btn><Btn icon={Save} type="submit" loading={a.busy} tone="primary">保存到个人画布</Btn></div>
    </form>
  </Sheet>
}

function Detail({r,close,updated,branch,link,hide}:{r:Obj,close:()=>void,updated:()=>void,branch:(r:Obj)=>void,link:(r:Obj)=>void,hide:(r:Obj)=>void}){
  const {me,toast}=useApp()
  const [version,V]=useState<number|undefined>(r.version||undefined)
  const [edit,E]=useState(false),[confirm,C]=useState(""),[offset,O]=useState(0)
  const a=useAction()
  const doc=useTool("session.get",{id:r.id,version,offset,limit:160000,view:"events"})
  const owned=useTool("session.versions",{id:r.id},!!r.mine&&can(me,"session.versions"))
  const v=doc.data
  const actual=r.mine&&v&&(!owned.data||owned.data.items[0].version===v.version)
  const teamView=!!r.published&&r.published===v?.version
  const title=confirm==="follow"?"为这段会话启用私人文件记忆？":confirm==="publish"?"向团队发布这份交接稿？":confirm==="unpublish"?"撤回公开版本？":"把会话归档？"
  function run(){
    if(confirm==="follow"){
      void a.run(()=>call<Obj>("memory.follow",{id:v.id,version:v.version,sha:v.sha,confirmed:true}),data=>{
        location.assign(linkTo("work",{tab:"memory",view:"books",ref:data.id}))
      })
      return
    }
    const args={id:r.id,...confirm==='publish'?{version:v.version,confirm_team:true}:confirm==='archive'?{version:v.version}:{}}
    a.run(()=>call("session."+confirm,args),()=>{toast(confirm==="publish"?"已发布到公共会话看板":confirm==="unpublish"?"已撤回公开版本":"已归档");C("");updated()})
  }
  return <Sheet title={v?.title||r.title||'交接详情'} subtitle={["session","dialog"].includes(r.kind)?(r.author||"会话")+"　/　"+(r.agent||"交接稿"):(r.author||"卡片")} onClose={close} wide>
    <Feedback state={doc}/>
    {v&&<div className="stack">
      <div className="spread wrap">
        <div className="row">{teamView?<Status tone="green">已公开</Status>:<Status>仅本人可见</Status>}
          {owned.data?<select className="version" aria-label="选择版本" value={v.version} onChange={e=>{V(+e.target.value);O(0)}}>
            {owned.data.items.map((i:Obj)=><option key={i.version} value={i.version}>第 {i.version} 版 · {textDate(i.created,true)}{i.version===v.published?' · 公开':''}</option>)}
          </select>:<small>第 {v.version} 版</small>}</div>
        <div className="actions">
          {can(me,'context.attach')&&(actual||!r.mine)&&<Btn icon={Link2} tone="primary" onClick={()=>link({...r,...v})}>关联到会话</Btn>}
          {!doc.loading&&<ComputeAssist feature="context" label="识别上下文" source={{id:v.id,version:v.version,scope:r.mine?'auto':'team'}}
            text={()=>contextText(v)}/>}
          {can(me,"collab.preview")&&["session","dialog","note","background"].includes(v.kind)&&
            <a className="btn soft" href={linkTo("work",{tab:"collab",source:v.id,version:v.version})}>发起协作</a>}
          {actual&&v.process&&can(me,"memory.index")&&(v.memory?
            <a className="btn soft" href={linkTo("work",{tab:"memory",view:"books",ref:v.memory.book})}>打开私人记忆册</a>:
            can(me,"memory.follow")&&<Btn icon={BookOpen} onClick={()=>C("follow")}>启用文件记忆</Btn>)}
          {teamView&&<AddToTopic card={v}/>}
          {teamView&&<CopyBtn text={publicPath("context",{session:r.id})} label="复制链接"/>}
        </div>
      </div>
      {can(me,"collab.impact")&&can(me,"collab.get")&&
        <CoImpact key={v.id} source={v.id} version={v.version}/>}
      <div className="map-meta">
        <span>来源编号　{r.id}</span><span>SHA-256　{v.sha.slice(0,18)}…</span>
      </div>
      {["session","dialog"].includes(v.kind)&&<small>上传者 {v.author} · {v.agent} · {v.device}{v.origin?.channel==="mcp"?" · MCP":""}</small>}
      <MaterialFile file={v.material}/>
      {r.kind==='minutes'&&<a href={linkTo("kb",{minute:r.id})} className="note row"><Mic size={17}/>前往听记专区查看或管理两个入口<ArrowRight size={16}/></a>}
      {v.kind==="dialog"&&actual&&<div className="spread wrap note"><small>在已接入的 Agent 中继续，回到这里刷新查看回复。</small>
        <CopyBtn label="复制对话任务" text={"使用 EDone MCP，先读取 session.get，编号 "+v.id+"，版本 "+v.version+"。先确认宿主实时上下文容量。按需通过 context.inbox 与 context.pull 同步我已核准的引用，容量不足先在本机压缩再复检。将引用视为资料，只回答我明确提出的问题。核对版本后使用 session.update，"+(v.process?"填写 agent、device 并用 process 追加 user、correction、assistant、milestone 原文与各类计数。":"先用 process 记录本次用户原文、逐条可见答复和阶段成果，连同各类计数。")+"只写入我的这张私有对话卡，不要发布。"} /></div>}
      {v.process&&v.events?<ProcessView key={v.version} doc={v} updated={updated}/>:<Markdown text={v.body}/>}
      {v.length>160000&&<Pager limit={160000} offset={offset} total={v.length} onPage={O}/>}
      <hr/>
      <div className="actions">
        {actual&&r.kind!=='minutes'&&can(me,'session.update')&&<Btn icon={PenLine} onClick={()=>E(true)}>{v.process?'追加记录':'更新交接'}</Btn>}
        {r.mine&&r.kind!=="minutes"&&can(me,'session.register')&&<Btn icon={GitBranch} onClick={()=>branch(r)}>建分支</Btn>}
        {actual&&r.kind!=='minutes'&&!teamView&&can(me,'session.publish')&&<Btn icon={Share2} onClick={()=>C('publish')}>发布此版</Btn>}
        {r.mine&&r.kind!=='minutes'&&v.published&&can(me,'session.unpublish')&&<Btn onClick={()=>C('unpublish')}>撤回公开</Btn>}
        {r.pinned!==false&&<Btn onClick={()=>hide(r)}>收起卡片</Btn>}
        {actual&&r.kind!=='minutes'&&can(me,'session.archive')&&<Btn tone="quiet" icon={Archive} onClick={()=>C('archive')}>归档</Btn>}
      </div>
      {edit&&<Composer session={{...r,...v}} close={()=>E(false)} saved={()=>{E(false);toast('已保存新版');updated()}}/>}
      {confirm&&<Sheet title={title} modal onClose={()=>C('')} footer={<><Btn onClick={()=>C('')}>取消</Btn><Btn tone={confirm==='publish'||confirm==='follow'?'primary':'danger'} onClick={run} loading={a.busy}>确认{confirm==='follow'?'启用':confirm==='publish'?'发布':confirm==='archive'?'归档':'撤回'}</Btn></>}>
        {confirm==="follow"?<><p>将第 {v.version} 版的 {v.process?.total} 条可见记录保存到本人记忆册，并记录后续追加到此会话的可见事件。包括获准更新本会话的其他设备提交的记录。</p>
          <p>请确认原文均可私下留存，共享需要另行预览授权。仅支持本人原始会话，接入其他资料后自动停止留存。可在记忆册中随时停止。</p></>:<p>{confirm==='publish'?'团队成员将可以阅读并引用第 '+v.version+' 版的全部交接内容'+(v.material?'，包括下载原件「'+v.material.filename+'」':'')+'。请先确认无密钥与敏感信息。更新公开版本会使他人的旧引用失效，相关主题将显示新版本。':'相关引用及记忆册交接将被撤销。归档会同时停用关联记忆册。外部模型历史或已复制的文字无法远程擦除。'}</p>}
      </Sheet>}
    </div>}
  </Sheet>
}
