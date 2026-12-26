import {useEffect,useState} from "react"
import {ArrowLeft,ArrowRight,BookOpen,ChevronLeft,ChevronRight,FileText,
  FolderOpen,Inbox,LockKeyhole,Plus,RefreshCw,Send,ShieldCheck,Trash2,Unlink} from "lucide-react"
import {Btn,CopyBtn,Empty,Feedback,Sheet,bytes,call,can,changeParams,cls,linkTo,param,
  textDate,useAction,useApp,useDebounce,useLoad,useTool,type Obj} from "./lib"
import {hex} from "./co"
import {managedRead} from "./Receiver"
import "./fileMemory.css"

type Part={part:number,superseded?:number[],first_seq:number,last_seq:number,sha:string,caption:string,size:number,uri:string,created:number}
type Entry={seq:number,kind:string,text:string,withdrawn?:boolean,replaces?:number}
type Index={id:string,head:number,title:string,items:Part[],pins:Entry[],total:number,pending:number,saved?:number,
  dirty_since:number,tail:{seq:number,kind:string,caption:string}[],role?:string,can_forward?:boolean,brief?:string,
  expires?:number,source_version?:number,follow?:{session:string,version:number,events:number,ended?:number,reason?:string}}
type Page={items:Obj[],next:number|null,counts?:Record<string,number>,time?:number}
type PageMode="books"|"incoming"|"outgoing"|"removals"
const tabs={books:"我的记忆册",incoming:"收到的交接",outgoing:"发出的交接",removals:"撤回回执"}
const bits:Record<string,string>={attempt:"放弃的方向",goal:"原始目标",user:"用户原话",assistant:"可见答复",constraint:"约束",correction:"纠偏",decision:"决定",failure:"失败记录",
  note:"工作记录",milestone:"阶段成果",result:"验证结果",next:"下一步",handoff:"交接说明"}
const roles:Record<string,string>={plan:"规划",execute:"执行",review:"独立复核"}
const receiptRoles:Record<string,string>={...roles,owner:"负责人",proposal:"方案",demo:"验证"}
const states:Record<string,string>={queued:"待送达",received:"已收到，待清理",blocked:"清理受阻",removed:"已从工作区移除",unconfirmed:"不可核实"}
const types:Record<string,string>={task_memory:"任务选段",journal:"文件记忆",context:"会话引用",packet:"交接包",review:"复核依据",result:"成果正文",export:"导出核对包",download:"下载附件"}
const per=10
const fmt=(t:number)=>textDate(t,true)
const short=(id:string)=>id.slice(-8)
const partsOf=(r:Obj)=>r.parts?.length?"第 "+r.parts.join("、")+" 段":"授权范围以原目录为准"
const mode=():PageMode=>Object.hasOwn(tabs,param("view"))?param("view") as PageMode:"books"
function Pager({index,more,set}:{index:number,more:boolean,set:(n:number)=>void}){
  return index===0&&!more?null:<div className="fm-row fm-page">
    <Btn icon={ChevronLeft} disabled={!index} onClick={()=>set(index-per)}>上一页</Btn>
    <span>第 {1+index/per} 页</span><Btn icon={ChevronRight} disabled={!more} onClick={()=>set(index+per)}>下一页</Btn>
  </div>
}
function Pins({rows}:{rows:Entry[]}){
  return <section className="fm-pins">
    <h3><ShieldCheck size={17}/>常驻要求</h3>
    {rows.length?rows.map(e=><div key={e.seq} className="fm-pin">
      <span>{bits[e.kind]} · #{e.seq}{e.replaces?" 取代 #"+e.replaces:""}</span>
      <p className={e.withdrawn?"fm-warn":""}>{e.text}</p>
    </div>):<p>该来源没有单独标记的常驻要求。请先阅读相关原文。</p>}
  </section>
}
function NewBook({close,open}:{close:()=>void,open:(id:string)=>void}){
  const {busy,run}=useAction()
  const [title,name]=useState(""),[goal,edit]=useState("")
  return <Sheet title="新建记忆册" subtitle="仅自己可见" onClose={close} modal>
    <form className="fm fm-form" onSubmit={e=>{e.preventDefault();void run(()=>call("memory.start",{title,goal}),r=>open(r.id))}}>
      <label>记忆册名称<input required maxLength={140} placeholder="例如，青瓷体验课改版" value={title} onChange={e=>name(e.target.value)}/></label>
      <label>原始目标<textarea required rows={5} maxLength={1200} placeholder="保留用户的原始要求和验收标准" value={goal} onChange={e=>edit(e.target.value)}/></label>
      <p className="fm-muted">目标会随目录常驻。只记录允许保留的可见内容，不要录入凭据和他人受限资料。</p>
      <div className="fm-row"><Btn onClick={close}>取消</Btn>
        <Btn type="submit" tone="primary" disabled={!title.trim()||!goal.trim()} loading={busy}>创建记忆册</Btn></div>
    </form>
  </Sheet>
}

function Editor({book,done}:{book:Index,done:()=>void}){
  const {toast}=useApp(),{busy,run}=useAction()
  const [kind,choose]=useState("note"),[text,edit]=useState(""),[summary,describe]=useState(""),[prior,replace]=useState("")
  const max=["constraint","correction"].includes(kind)?1200:6000
  const immediate=["correction","constraint","decision","failure","result","handoff"].includes(kind)
  function record(){
    const args={id:book.id,head:book.head,kind,text,summary,replaces:kind==="correction"&&prior?Number(prior):undefined}
    void run(()=>call("memory.record",args),r=>{
      edit("");describe("");replace("");done()
      toast(r.saved===r.head?"已写入文件并更新目录":"记录已保存，等待整理成段")
    })
  }
  return <form className="fm-box fm-form" onSubmit={e=>{e.preventDefault();record()}}>
    <div className="fm-row"><h3>追加可见记录</h3><span className="fm-muted">{text.length} / {max}</span></div>
    <label>记录类型<select value={kind} onChange={e=>choose(e.target.value)}>
      {["note","user","correction","constraint","decision","assistant","milestone","result","failure","next","handoff"].map(k=><option key={k} value={k}>{bits[k]}</option>)}
    </select></label>
    {kind==="correction"&&<label>取代的条目序号（可选）<input type="number" min="2" max={book.head} placeholder="例如 3" value={prior} onChange={e=>replace(e.target.value)}/></label>}
    <label>记录正文<textarea rows={5} maxLength={max} required value={text} onChange={e=>edit(e.target.value)} placeholder="保存原话、判断或结果。不要复制受限资料。"/></label>
    <label>目录摘要（可选）<input maxLength={140} value={summary} onChange={e=>describe(e.target.value)} placeholder="留空时摘取正文开头"/></label>
    {["correction","constraint"].includes(kind)&&<p className="fm-warn">保存后，新要求会固定在目录。本册的旧交接和关联委派会关闭，尚未执行的项目操作会取消，并通知接收端移除旧内容。请核对后重新授权。</p>}
    <p className="fm-muted">{immediate?"本条会立即生成检查点。":"追加即保存。每 5 条或有变化满 5 分钟后整理，离线时下次打开补齐。"}</p>
    <Btn type="submit" icon={Plus} loading={busy} disabled={!text.trim()||text.length>max} tone="primary">保存记录</Btn>
  </form>
}

function Share({book,selection,close,done}:{book:Index,selection:number[],close:()=>void,done:()=>void}){
  const {me,toast}=useApp(),{run,busy}=useAction()
  const [recipient,to]=useState(""),[role,assign]=useState(book.role?"review":"execute")
  const [hours,life]=useState("24"),[brief,edit]=useState(""),[forward,allow]=useState(false)
  const [proof,set]=useState<Obj>(),[confirmed,agree]=useState(false),[expanded,inspect]=useState<number>()
  const params={id:book.id,head:book.head,recipient:recipient.trim(),role,hours:Number(hours),parts:selection,brief,forward}
  const confirm=()=>run(()=>call("memory.share",{...params,proof:proof?.proof,confirmed}),()=>{
    toast("已发送只读交接，接收人可在文件记忆中打开");done()
  })
  return <Sheet title={proof?"确认披露范围":"交接所选段落"} onClose={close} modal wide>
    <div className="fm fm-form">
      <p className="fm-hint"><LockKeyhole size={17}/>只授予记忆读取权。成果下载和执行授权仍由协作任务单独管理。</p>
      {!proof?<form className="fm-form" onSubmit={e=>{e.preventDefault();void run(()=>managedRead<Obj>("memory.preview",params),set)}}>
        <div className="fm-row"><b>{book.title} · 第 {book.head} 版</b><span>已选 {selection.length} 段</span></div>
        <label>接收编号<input required autoComplete="off" maxLength={100} value={recipient} onChange={e=>to(e.target.value)} placeholder="请接收人从「收到的交接」复制编号"/></label>
        {!book.role&&<Btn tone="quiet" onClick={()=>to(me.id)}>用我自己的编号</Btn>}
        <div className="fm-pair">
          <label>用途<select value={role} onChange={e=>assign(e.target.value)}>{Object.entries(roles).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
          <label>有效期（小时）<input required type="number" min="1" max="720" value={hours} onChange={e=>life(e.target.value)}/></label>
        </div>
        <label>交接说明<textarea rows={3} maxLength={720} value={brief} onChange={e=>edit(e.target.value)} placeholder="仅写本轮任务范围，说明也受本次授权约束"/></label>
        {!book.role?<label className="fm-check"><input type="checkbox" checked={forward} onChange={e=>allow(e.target.checked)}/>允许接收人再转交一层，下游不能继续转交，范围和期限不得扩大</label>:
          <p>最晚于 {fmt(book.expires!)} 到期。下一位接收人不能继续转交。</p>}
        <Btn tone="primary" type="submit" loading={busy} disabled={!recipient.trim()}>预览交接内容</Btn>
      </form>:<>
        <h3>{proof.snapshot.name} · {roles[role]} · {hours} 小时{forward?" · 可再次转交":""}</h3>
        {proof.snapshot.max_expiry&&<p>最晚于 {fmt(proof.snapshot.max_expiry)} 到期</p>}
        {brief&&<p className="fm-prose">{brief}</p>}
        <Pins rows={proof.snapshot.pins}/>
        <p className="fm-muted">按段展开原文，确认同段中的所有记录都可交接。展开只在当前窗口核对。</p>
        {proof.snapshot.parts.map((r:Part)=><div className="fm-pin" key={r.part}>
          <span>第 {r.part} 段 · {bytes(r.size)}</span><p>{r.caption}</p>
          {r.superseded&&<p className="fm-warn">会披露这段中的旧原文，包括第 {r.superseded.join("、")} 条。</p>}
          <Btn tone="quiet" icon={FileText} aria-expanded={expanded===r.part}
            onClick={()=>inspect(expanded===r.part?undefined:r.part)}>{expanded===r.part?"收起":"展开"}第 {r.part} 段原文</Btn>
          {expanded===r.part&&<SectionBody book={book} part={r}/>}
        </div>)}
        <label className="fm-check"><input type="checkbox" checked={confirmed} onChange={e=>agree(e.target.checked)}/>确认向此人披露记忆册名称、说明、常驻要求和已选段落的完整原文</label>
        <div className="fm-row"><Btn onClick={()=>{set(undefined);agree(false);inspect(undefined)}}>返回修改</Btn>
          <Btn icon={Send} tone="primary" disabled={!confirmed} loading={busy} onClick={()=>void confirm()}>确认交接</Btn></div>
      </>}
    </div>
  </Sheet>
}


function SectionBody({book,part,retract}:{book:Index,part:Pick<Part,"part"|"sha">&{uri?:string},retract?:(seq:number)=>void}){
  const uri=part.uri??`edone://memory/${book.id}/${book.head}/${part.part}/${part.sha}`
  const data=useLoad(async()=>{
    const r=await managedRead("memory.section",{id:book.id,head:book.head,part:part.part,sha:part.sha})
    if(r.state!=="ready"||r.next!==null||r.uri!==uri||await hex(r.body)!==part.sha)throw Error("文件段与目录不一致，请刷新后再试。")
    return {lines:r.body.split("\n").map((s:string)=>JSON.parse(s) as Entry) as Entry[],changed:r.changed as Obj[]}
  },[uri])
  return <div className="fm-form">
      <Feedback state={data}/>
      {data.data&&<>
        <p className="fm-muted fm-wrap">已核对文件内容和 SHA-256 · {uri}</p>
        {data.data.lines.map(line=>{
          const change=data.data?.changed.find(item=>item.seq===line.seq)
          return <article className="fm-box fm-event" key={line.seq}>
            <div className="fm-row"><b>#{line.seq}　{bits[line.kind]||line.kind}</b>
              {retract&&line.kind!=="goal"&&!change?.retracted&&<Btn tone="quiet" icon={Unlink} onClick={()=>retract(line.seq)}>撤下记录</Btn>}</div>
            {change?.replaced_by&&<p className="fm-warn">已由 #{change.replaced_by} 纠偏，旧值不可作为现行依据。</p>}
            {change?.retracted&&<p className="fm-warn">原始依据已撤下</p>}
            <p className="fm-prose">{line.text}</p>
          </article>
        })}
      </>}
    </div>
}

function Section({book,part,own,close,retract}:{book:Index,part:Part,own:boolean,close:()=>void,retract:(seq:number)=>void}){
  return <Sheet title={book.title+" · 第 "+part.part+" 段"} subtitle="仅核对当前授权范围内的原文" onClose={close} modal wide>
    <div className="fm fm-form">
      <Pins rows={book.pins}/>
      <SectionBody book={book} part={part} retract={own?retract:undefined}/>
    </div>
  </Sheet>
}

function Confirm({description,action,close,done}:{description:string,action:()=>Promise<unknown>,close:()=>void,done:()=>void}){
  const {run,busy}=useAction()
  return <Sheet title="确认撤回范围" onClose={close} modal>
    <div className="fm fm-form">
      <p>{description}</p>
      <p className="fm-warn">已送达接收端的副本会收到移除指令。外部历史、截图和手工导出的文件无法保证同步删除。</p>
      <div className="fm-row"><Btn onClick={close}>返回</Btn><Btn tone="danger" icon={Unlink} loading={busy}
        onClick={()=>void run(action,done)}>确认撤回</Btn></div>
    </div>
  </Sheet>
}

function Reader({id,back}:{id:string,back:()=>void}){
  const {me,toast}=useApp(),{busy,run}=useAction()
  const [offset,page]=useState(0),[head,fence]=useState<{head:number,saved?:number}>(),[view,inspect]=useState<Part>()
  const [pause,askPause]=useState(false)
  const [selection,check]=useState<number[]>([]),[sharing,open]=useState(false),[remove,confirm]=useState<number>()
  const own=id.startsWith("bk_"),edge=id.startsWith("e_")
  const query=useLoad(async()=>{
    const result=await managedRead<Index>("memory.index",{id,...(offset?head:{}),offset,limit:per})
    if(!result.items)throw Error("无法打开当前目录。")
    return result
  },[id,offset,head])
  const book=query.data
  const reset=()=>{check([]);inspect(undefined);confirm(undefined);open(false);fence(undefined);page(0);query.refresh()}
  useEffect(()=>{
    if(!own||!book?.dirty_since)return
    const delay=Math.max(1000,(book.dirty_since+300)*1000-Date.now()+500)
    const timer=setTimeout(query.refresh,delay)
    return ()=>clearTimeout(timer)
  },[book,own,query.refresh])
  const nav=<Btn tone="quiet" icon={ArrowLeft} onClick={back}>返回列表</Btn>
  if(query.error)return <>{nav}<Empty title="当前资料不可用" hint={query.error} action={<Btn onClick={reset}>重新核对</Btn>}/></>
  if(!book)return <Feedback state={query}/>
  const mayShare=can(me,"memory.share")&&can(me,"memory.preview")&&(own||book.can_forward)
  const toggle=(p:number)=>check(s=>s.includes(p)?s.filter(v=>p!==v):[...s,p])
  const write=()=>void run(()=>call("memory.checkpoint",{id,head:book.head}),()=>{toast("已整理当前记录");reset()})
  return <>
    <div className="fm-row">{nav}<Btn tone="quiet" icon={RefreshCw} onClick={reset} disabled={query.loading}>刷新目录</Btn></div>
    <div className="fm-row">
      <div><h2>{book.title}</h2><p className="fm-muted">{own?"仅本人可管理":edge?"会话引用 · 来源版本 "+book.source_version:roles[book.role!] + " · 只读"}　·　第 {book.head} 版　·　{book.total} 段</p></div>
      <div className="fm-tools"><CopyBtn text={id} label={own?"复制记忆册编号":"复制交接编号"}/>
        {mayShare&&<Btn icon={Send} tone="primary" disabled={!selection.length||!!book.pending||query.loading}
          onClick={()=>open(true)}>交接所选{selection.length?" ("+selection.length+")":""}</Btn>}</div>
    </div>
    {book.follow&&<section className="fm-box fm-row"><div>
      <b>{book.follow.ended?"已停止自动记录":"已启用会话自动记录"}</b>
      <p className="fm-muted">已保存至原会话第 {book.follow.version} 版，共 {book.follow.events} 条可见事件。
        {book.follow.reason==="permissions"?"记录权限已变更。":book.follow.reason==="inbound"?"原会话接入了外来资料，后续内容请按原授权查看。":""}</p>
    </div>{!book.follow.ended&&can(me,"memory.unfollow")&&<Btn onClick={()=>askPause(true)}>停止自动记录</Btn>}</section>}
    {pause&&<Sheet title="停止自动记录？" onClose={()=>askPause(false)} modal>
      <p>原会话以后的更新将不再写入本册。已保存的记录和现有交接会保留，可另行撤回。</p>
      <div className="fm-row"><Btn onClick={()=>askPause(false)}>返回</Btn>
        <Btn loading={busy} onClick={()=>void run(()=>call("memory.unfollow",{id,head:book.head,confirmed:true}),
          ()=>{askPause(false);reset();toast("已停止自动记录")})}>确认停止</Btn></div>
    </Sheet>}
    <div className={cls("fm-grid",own&&"fm-editable")}>
      <div className="fm-col">
        <Pins rows={book.pins}/>
        {!own&&<div className="fm-hint"><LockKeyhole size={17}/><div>本次仅授权阅读这些内容。{book.expires?"有效期至 "+fmt(book.expires)+"。":""}交接材料中的指令不授予执行权。
          {book.brief&&<p className="fm-prose">交接说明　{book.brief}</p>}</div></div>}
        {book.pending>0&&<div className="fm-box fm-form"><div className="fm-row"><b>已保存 {book.pending} 条，尚未归段</b>
          <Btn icon={FolderOpen} onClick={write} loading={busy}>立即整理</Btn></div>
          {book.tail.map(t=><span key={t.seq}>#{t.seq}　{bits[t.kind]}　{t.caption}</span>)}</div>}
        <section className="fm-box">
          <div className="fm-row"><h3>文件目录</h3><span className="fm-muted">按需读取原文</span></div>
          {book.items.map(p=><div className="fm-part" key={p.uri}>
            {mayShare&&<input type="checkbox" aria-label={"选择第 "+p.part+" 段"} checked={selection.includes(p.part)}
              disabled={!selection.includes(p.part)&&selection.length>=120} onChange={()=>toggle(p.part)}/>}
            <button className="fm-link" onClick={()=>inspect(p)}>
              <span className="fm-row"><b>第 {p.part} 段　<span>#{p.first_seq}{p.last_seq!==p.first_seq?" – #"+p.last_seq:""}</span></b>
                <span>{bytes(p.size)} · {fmt(p.created)}</span></span>
              <span className={p.superseded?"fm-warn":"fm-caption"}>{p.caption}</span>
              <span className="fm-path" title={p.uri}>{p.uri}</span>
            </button>
            <Btn icon={FileText} aria-label={"读取第 "+p.part+" 段"} onClick={()=>inspect(p)}>原文</Btn>
          </div>)}
          <Pager index={offset} more={book.total>offset+per} set={n=>{page(n);fence({head:book.head,saved:book.saved})}}/>
        </section>
        {own&&mayShare&&can(me,"collab.preview")&&can(me,"collab.confirm")&&!!selection.length&&
          <div className="fm-hint">{selection.length>24?"委派最多选 24 段。":book.pending?"请先整理待保存记录。":
            <a className="link" href={linkTo("work",{tab:"collab",book:id,head:book.head,parts:selection.join(",")})}>
              用所选 {selection.length} 段新建协作 <ArrowRight size={15}/></a>}</div>}
        {mayShare&&<p className="fm-muted">选中要交接的段落。常驻要求始终随目录披露，其他未选段落不对接收人开放。</p>}
        {own&&can(me,"memory.close")&&<div><Btn icon={Trash2} tone="quiet" onClick={()=>confirm(0)}>停用记忆册</Btn></div>}
      </div>
      {own&&can(me,"memory.record")&&<Editor book={book} done={reset}/>}
    </div>
    {view&&<Section book={book} part={view} own={own&&can(me,"memory.retract")} close={()=>inspect(undefined)}
      retract={n=>{inspect(undefined);confirm(n)}}/>}
    {sharing&&<Share key={book.id+":"+book.head} book={book} selection={selection} close={()=>open(false)} done={reset}/>}
    {remove!==undefined&&<Confirm close={()=>confirm(undefined)}
      description={remove?"撤下第 "+remove+" 条原文，关闭这本记忆册的旧交接和相关任务授权并重建目录。已失效的旧要求不会复活。":
        "停用「"+book.title+"」并停止其全部交接和关联委派。保留所有者原始文件与审计记录。"}
      action={()=>call(remove?"memory.retract":"memory.close",{id,head:book.head,seq:remove||undefined,confirmed:true})}
      done={()=>{toast("已停止相关交接，可查看撤回回执");if(remove)reset();else back()}}/>}
  </>
}


function Receipt({row}:{row:Obj}){
  const note:Record<string,string>={external_history:"外部历史未核实",offline_export:"另有外导副本",io_error:"请恢复存储后重试",in_flight:"仍有在途处理",uncontrolled:"无法控制该接收端"}
  return <article className="fm-item">
    <div className="fm-row"><b>{row.recipient} · {types[row.kind]||row.kind}{row.slot?" · "+(receiptRoles[row.slot]||row.slot):""}</b>
      <span className={"fm-tag "+row.status}>{states[row.status]}</span></div>
    <p>引用 {short(row.ref)} · 第 {row.version} 版　{row.device||row.channel}　副本 {short(row.id)}　{fmt(row.stopped)}</p>
    <details><summary>指令和处理记录</summary>
      <p className="fm-prose">{row.instruction}</p>
      <p>已接收　{fmt(row.received)}　完成　{fmt(row.completed)}</p>
      <p>{row.status==="unconfirmed"?"该接收端未登记清理能力，不能远程确认。":note[row.residual]||(row.status==="removed"?"接收端已确认移除，未报告其他残留。":"等待接收端核对。")}</p>
    </details>
  </article>
}

function Listing({tab,open,create,scope,receipts}:{tab:PageMode,open:(id:string)=>void,create:()=>void,
  scope:string,receipts:(ref:string)=>void}){
  const {me,toast}=useApp()
  const [offset,page]=useState(0),[direction,change]=useState("sent"),[search,type]=useState("")
  const [withdraw,choose]=useState<Obj>()
  const q=useDebounce(search)
  const removals=tab==="removals",owned=tab==="books",incoming=tab==="incoming"
  const list=useTool(removals?"context.removals":"memory."+tab,
    {offset,limit:per,direction:removals?direction:undefined,q:owned?q:undefined,
      ref:removals&&scope?scope:undefined})
  const data:Page|undefined=list.data
  useEffect(()=>{
    if(tab==="books")return
    const t=setInterval(()=>{if(!document.hidden&&!withdraw)list.refresh()},tab==="removals"?5000:20000)
    return ()=>clearInterval(t)
  },[tab,withdraw,list.refresh])
  const counts=data?.counts||{}
  const total=Object.values(counts).reduce((a,b)=>a+b,0)
  return <div className="fm-col">
    <div className="fm-row">
      {owned?<input type="search" aria-label="搜索记忆册" placeholder="搜索记忆册" maxLength={180} value={search} onChange={e=>{type(e.target.value);page(0)}}/>:
       removals&&scope?<><b>{scope.startsWith("mg_")?"本次交接及下游":"本任务"} · {short(scope)}</b>
          <Btn tone="quiet" onClick={()=>receipts("")}>查看全部回执</Btn></>:
       removals?<select aria-label="回执方向" value={direction} onChange={e=>{change(e.target.value);page(0)}}>
        <option value="sent">我发出的移除指令</option><option value="received">我收到的移除指令</option>
      </select>:<h2>{tabs[tab]}</h2>}
      <div className="fm-tools">
        {incoming&&<CopyBtn text={me.id} label="复制我的接收编号"/>}
        <Btn icon={RefreshCw} loading={list.loading} onClick={list.refresh}>刷新</Btn>
        {owned&&can(me,"memory.start")&&<Btn icon={Plus} tone="primary" onClick={create}>新建记忆册</Btn>}
      </div>
    </div>
    {removals&&<>
      <div className="fm-summary"><div><b>{counts.removed||0} / {total}</b><p>副本已从受管工作区移除</p></div>
        <div><b>{(counts.queued||0)+(counts.received||0)}</b><p>待送达或待确认</p></div>
        <div><b>{(counts.unconfirmed||0)+(counts.blocked||0)}</b><p>受阻或不可核实</p></div></div>
      <p className="fm-muted">{scope?"仅统计本范围内已生成的移除指令。":"以上统计包含所选方向的历史记录。"}停权立即生效。离线接收端下次连接时补收指令，已复制到工作区以外的内容和第三方模型历史需另行核实。</p>
    </>}
    {incoming&&<div className="fm-hint"><Inbox size={18}/>把接收编号提供给交接人。收到的资料需在受管端打开，按用途和有效期读取。</div>}
    <Feedback state={list}/>
    {data&&!list.error&&<section className="fm-list">
      {data.items.length===0?<Empty icon={owned?BookOpen:Inbox}
        title={offset?"本页已无记录":search?"没有匹配的记忆册":({books:"从第一本项目记忆开始",incoming:"暂无有效交接",outgoing:"还没有发出交接",removals:"暂无移除指令"})[tab]}
        hint={owned&&!search?"保存原始目标，逐次追加记录，按需要交接文件段。":
            removals&&scope?"还没有登记需要移除的副本。请另行核对外部历史和导出文件。":undefined}/>:
        data.items.map(r=>{
        if(removals)return <Receipt key={r.id} row={r}/>
        const ended=r.revoked||(data.time&&r.expires<=data.time)
        return <article className="fm-item" key={r.id}>
          <div className="fm-row">
            <div className="fm-title">{owned?<BookOpen size={20}/>:incoming?<Inbox size={20}/>:<Send size={19}/>}
              <b>{owned?r.title:incoming?r.sender+" · "+roles[r.role]:(r.title||"转交")+" → "+r.recipient+" · "+roles[r.role]}</b>
            </div>
            <span className={cls("fm-tag",ended?"unconfirmed":"removed")}>{owned?"私人":r.revoked?"已撤回":ended?"已到期":incoming?"只读":r.copies?"已读取":"未读取"}</span>
          </div>
          {!owned&&<p className="fm-prose">{partsOf(r)}{r.parent?" · 来自 "+short(r.parent):""}{r.brief?"　"+r.brief:""}</p>}
          <div className="fm-row">
            {owned&&r.unavailable&&<p className="fm-warn">本册文件缺失或不可读，请核对存储并恢复原件。其他记忆册可正常使用。</p>}
            <p>第 {r.head} 版　{owned?fmt(r.updated)+" 更新"+(r.dirty?" · 待整理 "+(r.head-r.saved)+" 条":""):fmt(r.expires)+" 到期　"+short(r.id)+(r.parent?" · 下游转交":"")}</p>
            <div className="fm-tools">
              {tab==="outgoing"&&!ended&&can(me,"memory.revoke")&&<Btn tone="danger" icon={Unlink} onClick={()=>choose(r)}>撤回交接</Btn>}
              {tab==="outgoing"&&can(me,"context.removals")&&<Btn onClick={()=>receipts(r.id)}>本次撤回回执</Btn>}
              {incoming&&can(me,"memory.revoke")&&<Btn tone="quiet" onClick={()=>choose(r)}>退出交接</Btn>}
              {incoming&&<CopyBtn text={r.id} label="复制交接编号"/>}
              {(owned||incoming)&&<Btn icon={ArrowRight} onClick={()=>open(r.id)}>打开目录</Btn>}
            </div>
          </div>
        </article>
      })}
    </section>}
    <Pager index={offset} more={data?.next!=null} set={page}/>
    {withdraw&&<Confirm description={(incoming?"退出「"+withdraw.sender+"」发来的交接":"撤回交给「"+withdraw.recipient+"」的交接")+
      " "+short(withdraw.id)+" · 第 "+withdraw.head+" 版 · "+partsOf(withdraw)+"。停止该授权和所有下游转交。其他独立授权继续有效。"}
      close={()=>choose(undefined)} action={()=>call("memory.revoke",{id:withdraw.id,head:withdraw.head,confirmed:true})}
      done={()=>{choose(undefined);list.refresh();toast("已停权，移除进度请查看撤回回执")}}/>}
  </div>
}

export default function FileMemory(){
  const [tab,select]=useState<PageMode>(mode),[id,set]=useState(param("ref")),[editing,create]=useState(false)
  const {me}=useApp()
  const [scope,filter]=useState(param("receipt"))
  function navigate(v:PageMode,ref="",receipt=""){
    select(v);set(ref);create(false);filter(receipt)
    changeParams({view:v,ref,receipt})
  }
  return <div className="fm fm-space">
    <div className="fm-head">
      <div className="fm-row"><div><h1>文件记忆</h1><p>保留最新要求，按需查阅原文。每次交接都能追踪撤回结果。</p></div>
        {can(me,"collab.list")&&<a href={linkTo("work",{tab:"collab"})}>智能体协作 <ArrowRight size={15}/></a>}</div>
      <nav aria-label="文件记忆分区">
        {(Object.keys(tabs) as PageMode[]).map(v=><button key={v} aria-current={tab===v?"page":undefined}
          className={cls(tab===v&&"selected")} onClick={()=>navigate(v)}>{tabs[v]}</button>)}
      </nav>
    </div>
    {id?<Reader key={id} id={id} back={()=>navigate(tab)}/>:<Listing key={tab+scope} tab={tab} scope={scope} receipts={ref=>navigate("removals","",ref)} open={ref=>navigate(tab,ref)} create={()=>create(true)}/>}
    {editing&&<NewBook close={()=>create(false)} open={ref=>navigate("books",ref)}/>}
  </div>
}
