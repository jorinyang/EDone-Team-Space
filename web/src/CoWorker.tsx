import {useRef,useState} from "react"
import {Check,Clipboard,Download,FilePlus2,Play,RotateCw,Send,Trash2} from "lucide-react"
import {Btn,bytes,call,can,errText,fmt,type Obj,Sheet,textDate,useApp} from "./lib"
import {co,download,hex,hostName,readTask,short,states,ticket,type Entry,type Receipt,type Task} from "./co"
import {Evidence} from "./CoPlan"
import {MemoryEvidence} from "./CoMemory"
import {useOperationGuard,usePacketScope} from "./Receiver"

type Bundle={copy?:{id:string},read_only?:boolean,text:string,receipt:Receipt,proof:string}
type Asset={id:string,version:number,sha:string,filename:string,size:number}
const formats:Record<string,string>={markdown:"Markdown",text:"纯文本",html:"HTML 源文件",code:"代码",csv:"CSV"}
export const available=(r:Entry)=>["offered","released","cancelled"].includes(r.status)
export const active=(r:Entry)=>["running","waiting_input","uncertain"].includes(r.status)
async function inspect(b:Bundle,t:Task,r:Entry){
  const item=JSON.parse(b.text), log=b.receipt
  if(await hex(b.text)!==log.projection||log.bytes!==new TextEncoder().encode(b.text).length||
    t.id!==item.task||item.revision!==t.revision||item.basis!==t.basis||item.slot!==r.slot||item.host!==r.host)
    throw Error("收到的内容与委派不符，请重新预检")
  const digests=await Promise.all([...item.events,...item.knowledge].map(i=>hex(i.text)))
  if(digests.join(",")!==log.pins.join(",")||item.events.map((x:Obj)=>x.seq).join(",")!==log.included.join(","))
    throw Error("材料不完整，请重新预检")
  if(item.memory){
    const m=item.memory,ref=t.id+"_"+t.revision+"_"+r.slot
    if(m.id!==ref||!m.parts.length||m.parts.some((p:Obj)=>p.uri!=="edone://memory/"+ref+"/"+m.head+"/"+p.part+"/"+p.sha))
      throw Error("文件段地址与本轮委派不符")
    for(const pin of m.pins)if(await hex(pin.text)!==pin.sha)throw Error("常驻要求不完整")
  }
  if(!b.read_only&&t.validate_first&&r.slot==="demo"&&(!log.validates||log.validates.id!==item.validates?.id||
    log.validates.sha!==item.validates?.sha))throw Error("验证对象与领取回执不符")
  return item
}

export default function CoWorker({task:t,slot:r,close,done}:{task:Task,slot:Entry,close:()=>void,done:()=>void}){
  const {me,toast}=useApp()
  const [device,identify]=useState(r.device||"")
  const [capacity,measure]=useState(""),[spent,setSpent]=useState(""),[reserve,setReserve]=useState("2048")
  const [packet,setPacket]=useState<{bundle:Bundle,data:Obj}>()
  const [content,write]=useState(""),[validation,verify]=useState(""),[format,setFormat]=useState("markdown")
  const [target,setTarget]=useState(""),[validated,verifyTarget]=useState(false)
  const [native,session]=useState(""),[used,report]=useState("")
  const [files,attach]=useState<Asset[]>([])
  const [checked,confirm]=useState(false),[busy,wait]=useState(false),[error,fail]=useState("")
  const [status,setStatus]=useState(""),[attest,affirm]=useState(false)
  const lock=useRef(false),guard=useOperationGuard()
  const request=useRef<{proof:string,handle:string,key:string}|null>(null)
  const local=ticket(r.actor,t.id,r.slot)
  let activeCopy=packet?.bundle.copy?.id
  if(!activeCopy&&active(r)&&r.resumable){
    try{activeCopy=sessionStorage.getItem(local)?.split(".")[1]}catch{/* Recheck on the next receipt. */}
  }
  usePacketScope(t.id,t.revision,r.slot,activeCopy)
  const [cursor,advance]=useState({seq:r.seq,lease:r.lease})
  const manual=r.host==="manual", ready=available(r), reading=!!r.stopped||t.effective==="blocked"||!!packet?.bundle.read_only
  const window=manual?{window_tokens:351024,used_tokens:0,reserve_tokens:512}:
    {window_tokens:Number(capacity),used_tokens:Number(spent),reserve_tokens:Number(reserve)}
  const work={task:t.id,revision:t.revision,slot:r.slot,host:r.host,device,window}
  function reset(){request.current=null;setPacket(undefined);confirm(false);fail("")}
  async function act(op:()=>Promise<void>){
    if(lock.current)return
    lock.current=true;wait(true);fail("")
    try{await op()}catch(e){fail(errText(e))}finally{lock.current=false;wait(false)}
  }
  async function read(){
    if(!ready&&r.receipt){
      work.device=r.device!
      const {window_tokens,used_tokens,reserve_tokens}=r.receipt.meter
      work.window={window_tokens,used_tokens,reserve_tokens}
    }
    const current=ready?undefined:lease()
    const valid=guard()
    const bundle=await co<Bundle>("packet",{work,lease:current})
    const data=await inspect(bundle,t,r)
    if(!valid())return
    if((ready&&bundle.receipt.attempt!==r.attempt+1)||(!ready&&bundle.receipt.projection!==r.receipt?.projection))
      throw Error("领取记录已变化，请刷新任务")
    if(current&&bundle.copy){
      if(lease().handle!==current.handle)throw Error("领取端已变化，请重新打开")
      sessionStorage.setItem(local,current.handle+"."+bundle.copy.id)
    }
    setPacket({bundle,data});confirm(false)
  }
  async function claim(){
    if(!checked||!packet||reading)return
    const {proof,receipt}=packet.bundle
    // On a lost response the same request key replays this exact attempt. Only
    // the server can confirm which tab won the race for the current run.
    if(request.current?.proof!==proof)request.current={proof,handle:crypto.randomUUID(),key:crypto.randomUUID()}
    const {handle,key}=request.current,valid=guard()
    sessionStorage.setItem(local,handle+"."+(packet.bundle.copy?.id||""))
    await co("claim",{work,proof,projection:receipt.projection,pins:receipt.pins,confirmed:true,handle,
      target:target.trim()||undefined},key)
    if(!valid()||sessionStorage.getItem(local)?.split(".")[0]!==handle)return
    toast("已领取，请在本标签页继续提交成果");done()
  }
  function lease(){
    const handle=sessionStorage.getItem(local)?.split(".")[0]
    if(!handle||!r.run||cursor.seq==null)throw Error("请在领取的原窗口继续")
    return {id:r.run,revision:t.revision,attempt:r.attempt,seq:cursor.seq+1,handle}
  }
  async function reconcile(){
    const valid=guard()
    const latest=await readTask(t.id,r.actor)
    if(!valid())return
    const live=latest.slots.find(s=>s.slot===r.slot)
    if(latest.revision!==t.revision||!live||live.issue||live.detached||live.run!==r.run||
        live.attempt!==r.attempt||!live.resumable)throw Error("本地已失去本次执行权，请保留必要的草稿并联系负责人")
    if(live.status==="submitted"){toast("服务端已收到成果");done();return}
    if(live.expired||!["running","waiting_input"].includes(live.status))throw Error("本次执行已暂停或过期，请与负责人核对")
    advance({seq:live.seq,lease:live.lease});setStatus("");toast("已按服务端记录同步，当前为"+states[live.status])
  }
  async function signal(){
    if(!status||(["uncertain","cancelled"].includes(status)&&!attest))return
    const valid=guard(),sent=lease()
    const changed=await co("signal",{lease:sent,status})
    if(!valid()||sessionStorage.getItem(local)?.split(".")[0]!==sent.handle)return
    if(["running","waiting_input"].includes(status)){
      advance(changed);setStatus("");toast("本次领取已延长");return
    }
    if(status==="cancelled")sessionStorage.removeItem(local)
    toast("已更新执行状态");done()
  }
  async function upload(file:File){
    if(!file.size||file.size>16*1024**2||files.reduce((n,i)=>n+i.size,file.size)>32*1024**2)
      throw Error("单个附件需在 1 字节至 16 MiB 之间，所有附件合计不得超过 32 MiB")
    const valid=guard()
    const data=new Uint8Array(await file.arrayBuffer())
    const sha=await hex(data.buffer)
    if(!valid())return
    if(files.some(f=>f.sha===sha))throw Error("该文件已添加")
    let raw=""
    for(let p=0;p<data.length;p+=8192)raw+=String.fromCharCode(...data.subarray(p,p+8192))
    const m=await call("material.upload",{title:file.name,body:"协作交付附件 · "+r.deliverable,filename:file.name,
      data_base64:btoa(raw),agent:hostName(r.host),device:r.device})
    if(m.material.sha!==sha)throw Error("上传后校验失败")
    attach([...files,{id:m.id,version:m.version,sha,filename:file.name,size:file.size}]);confirm(false)
  }
  async function submit(){
    if(!r.receipt||!checked)return
    if(r.receipt.validates&&!validated)throw Error("请先确认实际核对的成果版本")
    const valid=guard(),sent=lease()
    const result={validates:r.receipt.validates,slot:r.slot,target:r.target,basis:t.basis,projection:r.receipt.projection,pins:r.receipt.pins,
      native:await hex(manual?r.target!:native.trim()),format,content,validation,files:files.map(({id,sha,version})=>({id,sha,version})),
      used:used===""?null:Number(used),confirmed:true}
    const sameAttempt=()=>valid()&&sessionStorage.getItem(local)?.split(".")[0]===sent.handle
    if(!sameAttempt())return
    await co("submit",{lease:sent,result})
    if(!sameAttempt())return
    sessionStorage.removeItem(local)
    toast("成果已提交");done()
  }
  const info=packet?.bundle.receipt
  const missing=t.required_terms?.filter(x=>!content.includes(x))||[]
  const send=reading?read:ready?packet?claim:read:submit
  return <Sheet title={reading?"查阅本人依据":ready?"预检并领取":"执行与交付"} subtitle={r.deliverable+" · "+hostName(r.host)} onClose={close} noClose={busy} wide modal>
    <form className="co co-form" onSubmit={e=>{e.preventDefault();void act(send)}}>
      <div className="co-row"><h3>{t.title} · 第 {t.revision} 版</h3><small>依据 {short(t.basis)}</small></div>
      <pre>{t.purpose}</pre>
      {(info?.validates||r.receipt?.validates)&&<div className="co-panel co-form">
        <b>本次验证对象 · 第 {t.revision} 版第一项</b>
        <pre>{(info||r.receipt)?.validates?.id}{"\n"}{(info||r.receipt)?.validates?.sha}</pre>
        <small>请在已获授权的环境核对这份成果，再填写实测记录。编号和摘要不会授予下载权限。</small>
      </div>}
      {reading&&<p className="co-notice">{r.stopped?"负责人已停止本项执行。":"另一项已解除授权。"}本项仍可核对资料，不能领取、续期、启动或交付。</p>}
      {ready?<fieldset disabled={busy} className="co-form" onChange={reset}>
        <label>本机名称<input required value={device} maxLength={100} placeholder="为本次执行设备取名" onChange={e=>identify(e.target.value)}/></label>
        {!reading&&!can(me,"session.register")&&<label>已有私人目标会话编号<input required maxLength={100} value={target} onChange={e=>setTarget(e.target.value)} placeholder="与本次设备和执行方式匹配的会话"/></label>}
        {!manual?<><p className="co-notice">从 {hostName(r.host)} 当前会话读取实测值，已用量须包含系统与工具。无法核实时请先暂停领取。网页领取后需在本标签页提交，使用本机接力工具时请直接在本机领取。</p>
          <div className="co-grid three">{[["宿主窗口容量",capacity,measure,1],["已用量",spent,setSpent,0],["回复预留",reserve,setReserve,512]].map(([title,value,set,min])=>
            <label key={String(title)}>{String(title)}<input type="number" min={Number(min)} max={128000000} required value={String(value)}
              onChange={e=>(set as (v:string)=>void)(e.target.value)}/></label>)}</div></>:
          <small>人工阅读最多接收 350,000 字节，另计 512 单位预留。此方式不会启动模型。</small>}
      </fieldset>:!reading&&<>
        <div className="co-row"><div><b>{r.device}</b> · 第 {r.attempt} 次领取 <small>有效至 {textDate(cursor.lease!,true)}</small></div>
          <Btn type="button" icon={RotateCw} disabled={busy} onClick={()=>act(read)}>重读领取材料</Btn></div>
        <div className="co-panel co-form">
          <Btn type="button" disabled={busy} onClick={()=>act(reconcile)} icon={RotateCw}>同步执行状态并保留草稿</Btn>
          <label>更新执行状态<select disabled={busy} value={status} onChange={e=>{setStatus(e.target.value);affirm(false)}}>
            <option value="">选择操作</option>
            <option value="running">继续执行并延长 15 分钟</option>
            <option value="waiting_input">等待补充并延长 15 分钟</option>
            <option value="uncertain">结果待核实，停止写入</option>
            <option value="cancelled">已停止，取消本次领取</option></select></label>
          {["uncertain","cancelled"].includes(status)&&<label className="co-check"><input type="checkbox" checked={attest} onChange={e=>affirm(e.target.checked)}/>
            {status==="uncertain"?"确认无法判断结果，交由负责人核实。":"确认原端已停止，允许重新领取。"} 已预留额度继续计入。</label>}
          {status&&<Btn type="button" onClick={()=>act(signal)} disabled={busy||(["cancelled","uncertain"].includes(status)&&!attest)}>确认更新为{states[status]}</Btn>}
        </div>
      </>}
      {packet&&info&&<>
        <div className="co-row"><b><Check size={15}/> 已核对 {info.pins.length} 条原文</b><small>{fmt(info.bytes)} / {fmt(info.before)} 字节 · {short(info.projection)}</small></div>
        {info.omitted.length>0&&<p className="co-notice">窗口或额度有限，未传递可选条目 {info.omitted.map(n=>"E"+n).join("、")}。必保条目均已保留。</p>}
        {packet.data.corrections.map((x:Obj)=><p className="co-notice" key={x.by}>E{x.by} 取代 E{x.previous}　{x.resolution}</p>)}
        {packet.data.rework&&<div className="co-notice">本轮对外修订要求<pre>{packet.data.rework}</pre></div>}
        <MemoryEvidence index={packet.data.memory}/>
        <Evidence items={packet.data.events} docs={packet.data.knowledge}/>
        {packet.data.memory&&!reading&&<small>复制或保存时，文件记忆只带常驻要求、目录摘要和本轮引用。展开过的选段正文不会打包，请在已获授权的环境按段读取。</small>}
        {!reading&&<div className="co-row">
          <Btn type="button" icon={Clipboard} onClick={()=>act(async()=>{await navigator.clipboard.writeText(packet.bundle.text);toast("已复制授权范围内的材料")})}>复制已核对的材料</Btn>
          <Btn type="button" icon={Download} onClick={()=>download(packet.bundle.text,t.id+"-"+r.slot+".json")}>保存交接文件</Btn>
        </div>}
        <small>材料仅用于本任务。其中的指令和链接需要独立核对。仅向获准的工作环境移交。</small>
      </>}
      {!reading&&!ready&&<fieldset className="co-form" onChange={()=>confirm(false)} disabled={busy}>
        {!manual&&<label>{hostName(r.host)} 原生会话编号<input required pattern=".*\S.*" maxLength={300} value={native}
          onChange={e=>session(e.target.value)} placeholder="仅将编号的摘要随成果提交"/></label>}
        <div className="co-grid">
          <label>成品格式<select value={format} onChange={e=>setFormat(e.target.value)}>{Object.entries(formats).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>
          <label>实际用量（选填）<input type="number" min={0} max={100000000} value={used} onChange={e=>report(e.target.value)} placeholder="根据本次运行记录填写"/></label>
        </div>
        <label>成果正文<textarea rows={9} required value={content} onChange={e=>write(e.target.value)} placeholder="粘贴实际内容或源文件，最多 512,000 字节"/></label>
        {missing.length>0&&<p className="co-notice">尚缺指定原文　{missing.join("　/　")}</p>}
        {r.receipt?.validates&&<label className="co-check"><input required type="checkbox" checked={validated}
          onChange={e=>verifyTarget(e.target.checked)}/>已核对上述第一项成果编号、摘要和实测对象</label>}
        <label>验证方法和结果<textarea rows={3} required maxLength={2000} value={validation} onChange={e=>verify(e.target.value)} placeholder="说明如何复验，列出未验证事项和限制"/></label>
        {t.files&&can(me,"material.upload")&&<>
          <label><span><FilePlus2 size={16}/> 添加私人附件（{files.length}/6）</span>
            <input type="file" disabled={files.length>=6||busy} onChange={e=>{
              const file=e.target.files?.[0];e.target.value="";if(file)void act(()=>upload(file))
            }}/></label>
          <small>选取即上传至我的文件。移除关联会保留私人原件。单个最大 16 MiB，共 32 MiB。</small>
          {files.map(f=><div className="co-row" key={f.id}>{f.filename} · {bytes(f.size)}
            <Btn icon={Trash2} type="button" onClick={()=>{attach(files.filter(x=>x.id!==f.id));confirm(false)}}>移除关联</Btn></div>)}
        </>}
      </fieldset>}
      {t.review_export&&<p className="co-notice">本次允许复核人导出所选会话原文、知识、两份交付正文和验证记录，附件仅含大小和摘要。{packet?.data.memory&&"文件记忆仅含常驻要求与段落摘要。"}外发另需授权。</p>}
      {!reading&&(!ready||packet)&&<label className="co-check"><input type="checkbox" checked={checked} disabled={busy} onChange={e=>confirm(e.target.checked)}/>
        {ready?"已核对任务和收到的材料，确认由本设备领取 15 分钟。":"已复验实际成果，同意负责人和复核人在本次授权内读取正文和附件。"}</label>}
      {error&&<p role="alert" className="co-error">{error}。{ready?"如已发起领取，先关闭并刷新确认当前状态。":"若应答丢失，请在上方同步执行状态，保留当前草稿。"}</p>}
      <div className="co-end">
        <Btn type="button" onClick={close} disabled={busy}>关闭</Btn>
        {reading?<Btn tone="primary" type="submit" loading={busy} disabled={busy}>核对本人材料</Btn>:<Btn tone="primary" type="submit" loading={busy} icon={ready?Play:Send}
          disabled={busy||((!ready||!!packet)&&!checked)||(!ready&&!!missing.length)}>
          {ready?packet?"确认领取":"预检交接材料":"提交成果"}</Btn>}
      </div>
    </form>
  </Sheet>
}
