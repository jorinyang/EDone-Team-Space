import {useRef,useState} from "react"
import {Check,FileUp,LockKeyhole,Plus,Trash2} from "lucide-react"
import {Btn,errText,Sheet,useApp} from "./lib"
import {co,hex,hostName,hosts,kinds,type Host} from "./co"
import {selectedHistory} from "./coSource"

type Item={kind:string,text:string}
const empty=():Item[]=>[{kind:"user",text:""}]

export default function CoImport({close,saved}:{close:()=>void,saved:(id:string)=>void}){
  const {toast}=useApp()
  const [tab,setTab]=useState("manual")
  const [events,setEvents]=useState<Item[]>(empty)
  const [source,setSource]=useState("")
  const [original,setOriginal]=useState("")
  const [title,setTitle]=useState("")
  const editedTitle=useRef(false)
  const [device,setDevice]=useState("")
  const [host,setHost]=useState<Host|"Antigravity">("manual")
  const [checked,confirm]=useState(false)
  const [channel,setChannel]=useState("dingtalk")
  const [sender,setSender]=useState("")
  const [prev,setPrev]=useState("")
  const [error,fail]=useState("")
  const [busy,wait]=useState(false)
  const flight=useRef(false)
  const [fallbackId]=useState(()=>crypto.randomUUID())
  const message=tab==="message"
  const file=tab==="source"
  const user=events.filter(e=>e.kind==="user"||e.kind==="correction").length
  function reset(mode:string){
    setTab(mode);fail("");setEvents(empty());setOriginal("");setSource("");confirm(false)
    setHost("manual");setPrev("");setTitle("");editedTitle.current=false
  }
  async function select(input:File){
    wait(true);setEvents([]);fail("");setOriginal("");confirm(false)
    if(!editedTitle.current)setTitle("")
    try{
      if(input.size>24*1024*1024)throw Error("请选择小于 24 MiB 的可见内容导出")
      if(/\.zstd?$/i.test(input.name))throw Error("请用本机桥接的 prepare 命令在本地解压 DSH 会话，再选择生成的文字审阅稿")
      const raw=new TextDecoder("utf-8",{fatal:true}).decode(await input.arrayBuffer())
      const picked=selectedHistory(raw)
      if(picked.selectedHash&&await hex(JSON.stringify(picked.events.map(e=>[e.kind,e.text])))!==picked.selectedHash)
        throw Error("审阅稿和本机提取的文字不一致，请重新导出")
      const hash=await hex(picked.sourceId||JSON.stringify(picked.events))
      if(!editedTitle.current&&picked.suggestedTitle)setTitle(picked.suggestedTitle)
      setOriginal(hash);setSource(hash.slice(0,12));setHost(picked.host);setEvents(picked.events)
    }catch(e){fail(errText(e))}
    finally{wait(false)}
  }
  function edit(i:number,delta:Partial<Item>){
    setEvents(prev=>prev.map((r,j)=>i===j?{...r,...delta}:r));confirm(false)
  }
  async function submit(){
    if(flight.current)return
    flight.current=true;fail("");wait(true)
    try{
      if(!checked||!events.length||events.some(x=>!x.text.trim()))throw Error("请填写并核对将要保存的内容")
      const result=message?await co("intake",{title,channel,sender,message_id:source,text:events[0].text,confirmed:true}):
        await co("capture",{title,device,host,source_key:original||await hex(source.trim()||fallbackId),
          events,confirmed:true,...(prev?{previous:Number(prev)}:{})})
      toast(result.existing?"已找到相同来源的原记录":"已保存为私人记录")
      saved(result.id)
    }catch(e){fail(errText(e))}
    finally{flight.current=false;wait(false)}
  }
  return <Sheet title="录入会话" subtitle="审阅后仅保存到自己的会话" onClose={close} wide modal noClose={busy}>
    <form className="co co-form" onSubmit={e=>{e.preventDefault();void submit()}} onChange={e=>{
      if(!(e.target instanceof HTMLInputElement&&e.target.type==="checkbox"))confirm(false)
    }}>
      <div className="co-pills">{[["manual","手工整理"],["source","本机导出"],["message","消息转入"]].map(([v,label])=>
        <button key={v} type="button" disabled={busy} aria-pressed={v===tab} onClick={()=>reset(v)}>{label}</button>)}</div>
      {file&&<label className="co-file"><FileUp size={19}/>选择 JSON 或 JSONL 会话
        <input disabled={busy} type="file" accept=".json,.jsonl" onChange={e=>{const f=e.target.files?.[0];if(f)void select(f)}}/>
        <small>浏览器只处理你选择的文件。原文件不会上传。DSH 压缩文件需先用本机桥接转换。</small></label>}
      <label>会话名称<input required maxLength={140} value={title} onChange={e=>{editedTitle.current=true;setTitle(e.target.value)}} placeholder="例如，订单签收口径复核"/></label>
      {message?<div className="co-grid2">
        <label>消息来源<select value={channel} onChange={e=>setChannel(e.target.value)}><option value="dingtalk">钉钉</option><option value="feishu">飞书</option><option value="manual">人工转交</option></select></label>
        <label>原消息编号<input value={source} required maxLength={100} pattern="[A-Za-z0-9_\-]+" onChange={e=>setSource(e.target.value)}/></label>
        <label>消息发起人（待核实）<input value={sender} required maxLength={140} onChange={e=>setSender(e.target.value)}/></label>
      </div>:<>
        <div className="co-grid2">
          <label>原始框架<select disabled={file&&!!original} value={host} onChange={e=>setHost(e.target.value as Host|"Antigravity")}>{!file&&<option value="Antigravity">Antigravity（手工选录计划）</option>}{hosts.map(k=><option key={k} value={k}>{hostName(k)}</option>)}</select></label>
          <label>设备别名<input value={device} required maxLength={60} placeholder="例如，项目电脑" onChange={e=>setDevice(e.target.value)}/></label>
          <label>{file?"来源摘要":"原会话标识（可选）"}<input value={source} readOnly={file} placeholder="留空时创建新会话" onChange={e=>setSource(e.target.value)}/></label>
          <label>追加到旧版（可选）<input type="number" min={1} placeholder="已核对的版本号" value={prev} onChange={e=>setPrev(e.target.value)}/></label>
        </div>
        <div className="co-row"><b>可见内容</b><small>{user} 条原话（含 {events.filter(r=>r.kind==="correction").length} 次纠偏） · {events.filter(r=>r.kind==="assistant").length} 条答复</small></div>
        {prev&&<p>请保留旧版全部可见内容和标记，仅在末尾追加新内容。</p>}
      </>}
      {events.map((r,i)=><div key={i} className="co-inputrow">
        {!message&&<div className="co-row">
          <select aria-label={"第 "+(i+1)+" 条类型"} value={r.kind} onChange={e=>edit(i,{kind:e.target.value})}>
            {Object.entries(kinds).filter(([k])=>k!=="handoff"&&(i>0||k==="user")&&(!file||k===r.kind||(
              ["user","correction"].includes(k)&&["user","correction"].includes(r.kind)))).map(([k,v])=><option key={k} value={k}>{i+1} · {v}</option>)}
          </select>
          {!file&&i>0&&<button type="button" aria-label="移除此条" onClick={()=>{setEvents(events.filter((_,n)=>n!==i));confirm(false)}}><Trash2 size={16}/></button>}
        </div>}
        <textarea rows={3} aria-label={"第 "+(i+1)+" 条内容"} required readOnly={file} value={r.text} placeholder={message?"粘贴已获授权的消息片段":"输入经核实的可见原文"} onChange={e=>edit(i,{text:e.target.value})}/>
      </div>)}
      {!file&&!message&&<Btn type="button" icon={Plus} onClick={()=>{setEvents([...events,{kind:"assistant",text:""}]);confirm(false)}}>增加一条</Btn>}
      <label className="co-check"><input type="checkbox" checked={checked} onChange={e=>confirm(e.target.checked)}/><LockKeyhole size={16}/>我已逐条检查，内容可由本人私有保存。</label>
      {error&&<div role="alert" className="co-error">{error}</div>}
      <Btn type="submit" tone="primary" icon={Check} loading={busy} disabled={!events.length||!checked||busy}>保存到我的会话</Btn>
    </form>
  </Sheet>
}
