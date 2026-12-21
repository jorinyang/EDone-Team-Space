import ComputeAssist from "./ComputeAssist"
import {useEffect,useMemo,useRef,useState} from "react"
import {ReactFlow,Background,BackgroundVariant,Controls,Handle,Position,MarkerType,MiniMap,useNodesState,useReactFlow} from "@xyflow/react"
import type {Node,NodeProps,Edge} from "@xyflow/react"
import {ArrowLeft,ArrowRight,ArrowUpRight,ChevronDown,CloudCheck,FolderInput,GripHorizontal,Layers3,Link2,List,Mic,Network,PenLine,Plus,RefreshCw,Share2,Trash2,Unlink,UsersRound,Waypoints} from "lucide-react"
import {Btn,call,can,cls,CopyBtn,Empty,errText,Feedback,Field,formVals,IconBtn,linkTo,Markdown,Obj,Pager,param,publicPath,SearchBox,Sheet,Status,Tabs,textDate,useAction,useApp,useDebounce,useLoad,useTool} from "./lib"
import {contextText,allCards,CardIcon,Composer,Connect,kinds,MaterialFile,ProcessView} from "./Map"
import TopicList,{EditTopic} from "./TopicList"
import "./topics.css"

type Item=Node<{r:Obj,open:(r:Obj)=>void,relate:(r:Obj)=>void,link:(r:Obj)=>void},"item">
const home=linkTo("context")
function Tile({data,selected}:NodeProps<Item>){
  const {me}=useApp(),r=data.r
  return <section className={cls("map-card topic-tile",selected&&"selected")}>
    <Handle type="target" position={Position.Left} title="关系指向的素材"/>
    <div className="spread card-head">
      <span className="row tight"><CardIcon kind={r.kind}/><small>{kinds[r.kind]?.[0]} · v{r.version}</small></span>
      <GripHorizontal size={17}/>
    </div>
    <button className="card-content nodrag" onClick={()=>data.open(r)}><strong className="clamp">{r.title}</strong><p className="clamp">{r.preview||"查看卡片"}</p></button>
    <div className="spread card-footer">
      <small className="truncate">{r.author}{["session","dialog"].includes(r.kind)?" · "+r.agent:""}</small>
      <div className="row tight">
        {can(me,"topic.relate")&&<button onClick={()=>data.relate(r)} className="nodrag" title="说明与另一张卡片的关系"><Network size={13}/>标注</button>}
        {can(me,"session.get")&&can(me,"context.attach")&&<button className="nodrag" onClick={()=>data.link(r)}><Link2 size={13}/>引用</button>}
      </div>
    </div>
    <Handle type="source" position={Position.Right} title="拖动连线，标注团队关系"/>
  </section>
}
const nodeTypes={item:Tile}

function Pick({graph,close,place,busy}:{graph:Obj,close:()=>void,place:(r:Obj)=>void,busy:boolean}){
  const [query,Q]=useState(""),[kind,K]=useState(""),[offset,O]=useState(0)
  const list=useTool("session.list",{scope:"team",kind:kind||null,q:useDebounce(query),limit:20,offset})
  const pinned=new Set(graph.items.map((r:Obj)=>r.id))
  return <Sheet title="从公共会话看板添加" subtitle={graph.topic.name+" · 仅团队公开版"} wide onClose={close}>
    <div className="stack">
      <Tabs items={[["","全部"],["session","会话"],["minutes","钉钉听记"],["material","素材卡"],["note","内容卡"],["background","背景卡"],["dialog","对话卡"]]} active={kind} choose={k=>{K(k);O(0)}}/>
      <SearchBox value={query} onChange={q=>{Q(q);O(0)}} placeholder="查找会话、素材、听记或发布人"/>
      <Feedback state={list} empty={!list.data?.total}><Empty title="暂无匹配的公开卡片" hint="先将资料保存到个人画布，核对后再发布。"/></Feedback>
      {list.data?.items.map((r:Obj)=><section className="board-entry panel" key={r.id}>
        <div className="row"><CardIcon kind={r.kind}/><b>{r.title}</b></div>
        <p className="clamp">{r.preview}</p>
        <div className="spread wrap"><small>{r.author}{["session","dialog"].includes(r.kind)?" · "+r.agent:""} · v{r.version} · {textDate(r.updated)}</small>
          <Btn icon={pinned.has(r.id)?CloudCheck:Plus} disabled={busy||pinned.has(r.id)} tone="soft" onClick={()=>place(r)}>{pinned.has(r.id)?"已加入":"加入此主题"}</Btn></div>
      </section>)}
      <Pager total={list.data?.total||0} limit={20} offset={offset} onPage={O}/>
    </div>
  </Sheet>
}

function ReadCard({r,close,remove,link,busy,updated}:{r:Obj,close:()=>void,remove:()=>void,link:(r:Obj)=>void,busy:boolean,updated:()=>void}){
  const {me}=useApp()
  const [removing,M]=useState(false),[offset,O]=useState(0)
  const doc=useTool("session.get",{id:r.id,version:r.version,offset,limit:160000,view:"events"},can(me,"session.get"))
  const v=doc.data
  return <Sheet title={r.title} subtitle={"团队公开版 v"+r.version+" · "+r.author+(["session","dialog"].includes(r.kind)?" · "+r.agent:"")} onClose={close} wide>
    <div className="stack">
      <div className="actions">
        {!doc.loading&&v&&v.published===r.version&&<ComputeAssist feature="context" label="识别上下文"
          source={{id:v.id,version:v.version,scope:"team"}} text={()=>contextText(v)}/>}
        {can(me,"context.attach")&&v&&v.published===r.version&&<Btn icon={Link2} tone="primary" onClick={()=>link(r)}>关联到我的会话</Btn>}
        <a className="btn" href={linkTo("context",{session:r.id})}>在个人画布打开<ArrowUpRight size={15}/></a>
        {r.kind==="minutes"&&<a className="btn" href={linkTo("kb",{minute:r.id})}><Mic size={15}/>查看听记</a>}
        {r.removable&&can(me,"topic.place")&&<Btn icon={Trash2} tone="quiet" onClick={()=>M(true)}>移出主题</Btn>}
      </div>
      {removing&&<section className="warn stack"><p>将移除此卡片及相关主题连线。其他主题、公共看板与个人引用保持不变。</p>
        <div className="actions"><Btn onClick={()=>M(false)}>取消</Btn><Btn tone="danger" onClick={remove} loading={busy}>确认移出</Btn></div></section>}
      {!can(me,"session.get")&&<p className="note">你可以整理这张卡片的标题，阅读正文需要会话读取权限。</p>}
      <Feedback state={doc}/>
      {v&&(v.published!==r.version?<p className="warn">公开版已变更，请刷新后再查看。</p>:<>
        {["session","dialog"].includes(v.kind)&&<small>上传者 {v.author} · {v.agent} · {v.device}</small>}
        <MaterialFile file={v.material}/>
        {v.events?<ProcessView doc={v} updated={updated}/>:<Markdown text={v.body}/>}
        {v.length>160000&&<Pager total={v.length} offset={offset} limit={160000} onPage={O}/>}
      </>)}
    </div>
  </Sheet>
}

function Relation({edge,items,submit,close,busy}:{edge:Obj,items:Obj[],submit:(v:Obj)=>void,close:()=>void,busy:boolean}){
  const [remove,R]=useState(false)
  const allowed=edge.editable!==false
  return <Sheet title={edge.label?"查看主题关系":"标注卡片关系"} subtitle="团队可见 · 不会向 Agent 注入内容" modal onClose={close}>
    <form className="stack" onSubmit={e=>{
      e.preventDefault()
      const f=formVals(e.currentTarget)
      submit({source:edge.src,target:edge.dst||f.target,label:f.label||edge.label,remove})
    }}>
      <Field label="来源"><strong>{items.find(x=>x.id===edge.src)?.title}</strong></Field>
      <Field label="指向">{edge.dst?<strong>{items.find(x=>x.id===edge.dst)?.title}</strong>:
        <select name="target" required defaultValue=""><option value="">选择另一张卡片</option>
          {items.filter(x=>x.id!==edge.src).map(x=><option value={x.id} key={x.id}>{x.title}</option>)}</select>}</Field>
      <Field label="关系说明"><input autoFocus name="label" defaultValue={edge.label||"提供依据"} readOnly={!allowed} required maxLength={28} placeholder="例如，补充证据、对照版本、修正假设"/></Field>
      {!allowed?<p className="note">标注人或主题管理员可以调整这条关系。</p>:<>
        {remove&&<p className="warn">确认只移除这条主题关系？</p>}
        <div className="actions end">
          {edge.label&&!remove&&<Btn icon={Unlink} tone="quiet" onClick={()=>R(true)}>移除连线</Btn>}
          <Btn onClick={()=>remove?R(false):close()}>取消</Btn>
          <Btn type="submit" loading={busy} tone={remove?"danger":"primary"}>{remove?"确认移除":"保存关系"}</Btn>
        </div>
      </>}
    </form>
  </Sheet>
}

export default function Topics(){
  const id=param("topic"),{toast,me}=useApp(),flow=useReactFlow<Item,Edge>()
  const data=useTool("topic.get",{id}),g=data.data,t=g?.topic
  const personal=useLoad(allCards,[],can(me,"canvas.graph")&&can(me,"session.list"))
  const [panel,P]=useState(""),[read,R]=useState<Obj>(),[edge,E]=useState<Obj>(),[connect,L]=useState<Obj>()
  const [created,C]=useState<Obj>(),[publish,A]=useState(false),[busy,B]=useState(false)
  const [list,V]=useState(()=>matchMedia("(max-width: 720px)").matches)
  const [nodes,N,changes]=useNodesState<Item>([])
  const dragging=useRef(false),first=useRef(true),viewKey=useRef("")
  const [find,Q]=useState("")
  const cards:Obj[]=g?.items||[],links:Obj[]=g?.links||[]
  const mine:Obj[]=(personal.data?.links||[]).filter((e:Obj)=>cards.some(c=>c.id===e.src))
  const personalNodes=useMemo(()=>(personal.data?.items||[]).map((r:Obj)=>({id:r.id,data:{record:r}})),[personal.data])
  const canPlace=can(me,"topic.place"),canLink=can(me,"topic.relate")
  function link(r:Obj){L({src:r.id,record:r});R(undefined);personal.refresh()}
  function refresh(){data.refresh();personal.refresh()}
  function close(){P("");R(undefined);E(undefined);L(undefined);C(undefined);A(false)}
  const idle=!panel&&!read&&!edge&&!connect&&!created&&!busy
  useEffect(()=>{
    if(!idle)return
    const timer=setInterval(()=>{if(!document.hidden&&!dragging.current)data.refresh()},20000)
    return ()=>clearInterval(timer)
  },[idle,data.refresh])
  useEffect(()=>{
    if(!g||dragging.current)return
    const key=g.topic.revision+"-"+g.items.map((c:Obj)=>c.id+"-"+c.version).join(".")
    if(viewKey.current===key&&!first.current)return
    viewKey.current=key
    N(g.items.map((r:Obj)=>({id:r.id,type:"item",ariaLabel:r.title,dragHandle:".card-head",
      position:{x:r.x,y:r.y},data:{r,open:R,relate:(x:Obj)=>E({src:x.id}),link}})))
    if(first.current&&!list&&g.items.length){
      first.current=false
      const timer=setTimeout(()=>flow.fitView({padding:.18,maxZoom:1,duration:190}),150)
      return ()=>clearTimeout(timer)
    }
  },[g,list])
  const edges:Edge[]=links.map(r=>({id:r.src+"-"+r.dst,source:r.src,target:r.dst,label:r.label,
    markerEnd:{type:MarkerType.ArrowClosed,color:"#08827b",width:17,height:17},style:{stroke:"#08827b",strokeWidth:2},
    labelStyle:{fill:"#086762",fontWeight:600},labelBgStyle:{fill:"#e1f7f4"},labelBgPadding:[7,5],labelBgBorderRadius:5,interactionWidth:24,data:r}))
  async function save(name:string,args:Obj,success:string,fit=false,keep=false){
    if(busy)return
    B(true)
    try{
      await call(name,{id,revision:t.revision,...args})
      if(success)toast(success)
      if(fit)first.current=true
      if(!keep)close()
    }catch(e){viewKey.current="";toast(errText(e),"err");close()}
    finally{B(false);data.refresh()}
  }
  async function publishCard(){
    if(!created||busy)return
    B(true)
    try{
      await call("session.publish",{id:created.id,version:created.version,confirm_team:true})
      const current=await call("topic.get",{id})
      try{
        await call("topic.place",{id,revision:current.topic.revision,session_id:created.id,version:created.version})
        first.current=true;toast("已发布并加入当前主题")
      }catch(e){toast("已发布到公共看板，未加入主题。"+errText(e),"err")}
      close();refresh()
    }catch(e){toast(errText(e),"err")}
    finally{B(false)}
  }
  function relate(e:Obj){
    if(!canLink||!e.src||!e.dst||e.src===e.dst)return
    E(links.find(x=>x.src===e.src&&x.dst===e.dst)||e)
  }
  const candidates=cards.filter(r=>(r.title+" "+r.author+" "+r.preview).toLowerCase().includes(find.trim().toLowerCase()))
  const name=(key:string)=>cards.find(x=>x.id===key)?.title
  if(!t||data.error)return <div className="stack padded"><a className="link" href={home}><ArrowLeft size={16}/>我的画布</a><Feedback state={data}/></div>
  const addButton=canPlace&&<Btn tone="primary" icon={FolderInput} onClick={()=>P("pick")}>从看板添加</Btn>
  const newButton=canPlace&&can(me,"session.register")&&<Btn icon={Plus} onClick={()=>P("new")}>新建卡片</Btn>
  return <div className="map topic-room">
    <div className="topic-header">
      <div className="spread wrap"><div className="row tight topic-nav">
        <a className="icon-btn" href={home} title="返回我的画布" aria-label="返回我的画布"><ArrowLeft size={18}/></a>
        <button className="topic-switch row tight" onClick={()=>P("switch")}><Layers3 size={16}/>主题画布<ChevronDown size={14}/></button>
        <h2 className="truncate" title={t.name}>{t.name}</h2>
        {t.manage&&can(me,"topic.update")&&<IconBtn title="管理主题" icon={PenLine} onClick={()=>P("edit")}/>}
      </div>
      <div className="actions topic-controls">
        <IconBtn title={list?"切换到画布":"切换到列表"} icon={list?Waypoints:List} onClick={()=>{first.current=true;V(!list)}}/>
        <IconBtn title="刷新主题和个人引用" icon={RefreshCw} onClick={refresh}/>
        <CopyBtn text={publicPath("context",{topic:id})} label="复制主题链接"/>
        {newButton}{addButton}
      </div></div>
      <div className="spread wrap topic-line"><div className="row tight">
        <small>{t.author} 发起 · {cards.length} 张卡片 · {links.length} 条关系</small>
        <span className="save-state" aria-live="polite"><CloudCheck size={14}/>{busy?"保存中":"团队共享"}</span>
      </div>
      <div className="row tight"><small className="desktop">连线标注资料关系，点击引用可接入个人会话</small>
        {can(me,"canvas.graph")&&<button className="link" onClick={()=>{personal.refresh();P("personal")}}><Link2 size={14}/>我的引用 · {mine.length}</button>}</div></div>
      {t.purpose&&<p title={t.purpose} className="topic-purpose clamp">{t.purpose}</p>}
    </div>
    {list&&cards.length>0?<div className="readable-map">
      <SearchBox value={find} onChange={Q} placeholder="按卡片、内容或作者查找"/>
      {candidates.map(r=><section key={r.id} className="panel board-entry">
        <div className="row"><CardIcon kind={r.kind}/><button onClick={()=>R(r)}><b>{r.title}</b></button></div>
        <p className="clamp">{r.preview}</p>
        <div className="spread wrap"><small>{r.author}{["session","dialog"].includes(r.kind)?" · "+r.agent:""} · v{r.version}</small><div className="actions">
          <Btn className="sm" onClick={()=>R(r)}>查看</Btn>
          {canLink&&<Btn className="sm" icon={Network} onClick={()=>E({src:r.id})}>标注关系</Btn>}
          {can(me,"context.attach")&&can(me,"session.get")&&<Btn className="sm" tone="soft" icon={Link2} onClick={()=>link(r)}>引用</Btn>}
        </div></div>
        {links.filter(e=>e.src===r.id).map(e=><button key={e.dst} className="row link" onClick={()=>E(e)}>{e.label}<ArrowRight size={14}/>{name(e.dst)}</button>)}
      </section>)}
      {!candidates.length&&<Empty title="未找到这张卡片"/>}
    </div>:<div className="canvas-shell">
      <ReactFlow<Item,Edge> nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodesChange={changes} minZoom={.15} maxZoom={1.65}
        onNodeDragStart={()=>{dragging.current=true}} onNodeDragStop={(_,n)=>{
          dragging.current=false;save("topic.place",{session_id:n.id,version:n.data.r.version,x:n.position.x,y:n.position.y},"")
        }} onConnect={c=>relate({src:c.source,dst:c.target})} onEdgeClick={(_,e)=>e.data&&E(e.data)}
        nodesDraggable={canPlace&&!busy} nodesConnectable={canLink&&!busy} multiSelectionKeyCode={null} selectionKeyCode={null} deleteKeyCode={null}
        fitView fitViewOptions={{padding:.18,maxZoom:1}} proOptions={{hideAttribution:true}}>
        <Background variant={BackgroundVariant.Dots} gap={22} color="#bed0e5"/><Controls showInteractive={false}/>
        {cards.length>=6&&<MiniMap className="desktop" pannable zoomable nodeColor="#65a6b4"/>}
      </ReactFlow>
      {!cards.length&&<div className="canvas-empty">
        <span className="topic-blank"><Waypoints size={26}/></span><h2>一起完善这张画布</h2>
        <p>可从看板选取已公开的会话、听记和文件，也可以新建卡片，经本人确认后加入。</p>
        <div className="actions">{newButton}{addButton}</div>
      </div>}
    </div>}
    {panel==="switch"&&<Sheet title="切换主题画布" subtitle="每个主题独立保存布局" wide onClose={close}><TopicList current={id}/></Sheet>}
    {panel==="edit"&&<EditTopic item={t} close={close} saved={v=>{close();if(v.archived)location.assign(linkTo("context",{board:"topics"}));else refresh()}}/>}
    {panel==="pick"&&<Pick graph={g} close={close} busy={busy} place={r=>save("topic.place",{session_id:r.id,version:r.version},"已加入当前主题",true,true)}/>}
    {panel==="new"&&<Composer close={close} saved={r=>{P("");C(r);personal.refresh()}}/>}
    {created&&<Sheet title="已保存到个人画布" subtitle="当前仅本人可见" modal onClose={close} noClose={busy}>
      <div className="stack">
        <p>将这张卡片加入「{t.name}」需先发布到公共会话看板。所有获授权的团队成员均可读取和引用全文{created.material?"、下载所附原件":""}。请先确认可以分享。</p>
        {can(me,"session.publish")&&<label className="check"><input type="checkbox" checked={publish} onChange={e=>A(e.target.checked)}/>已核对内容与分享范围，同意向团队披露</label>}
        <div className="actions end"><Btn onClick={close} disabled={busy}>仅自己保留</Btn>
          {can(me,"session.publish")&&<Btn icon={Share2} loading={busy} disabled={!publish} tone="primary" onClick={publishCard}>发布并加入主题</Btn>}</div>
      </div>
    </Sheet>}
    {read&&<ReadCard r={read} close={close} link={link} busy={busy} updated={()=>{close();refresh()}}
      remove={()=>save("topic.place",{session_id:read.id,version:read.version,remove:true},"已移出当前主题")}/>}
    {edge&&<Relation edge={{...edge,editable:canLink&&edge.editable!==false}} items={cards} close={close} busy={busy} submit={args=>save("topic.relate",args,args.remove?"关系已移除":"团队关系已保存")}/>}
    {panel==="personal"&&<Sheet title="我的引用" subtitle="仅本人可见 · 来源在当前主题内" onClose={close}>
      <div className="stack"><p className="note">移出主题不会剥离个人引用。管理所有引用请前往<a href={home} className="link">我的画布</a>。</p>
        <Feedback state={personal} empty={!mine.length}><Empty title="暂未引用本主题的卡片"/></Feedback>
        {mine.map(e=><button key={e.id} className="board-entry panel stack tight" onClick={()=>{P("");L({edge:e,src:e.src,dst:e.dst})}}>
          <b>{e.title} → {e.target_title}</b><span className="row"><Status tone={e.ack?"green":"blue"}>{e.ack?"已接收":"待同步"} · v{e.version}</Status>查看或剥离</span></button>)}
      </div></Sheet>}
    {connect&&<Connect data={connect} nodes={personalNodes} close={close} done={()=>{close();refresh()}}/>}
  </div>
}
