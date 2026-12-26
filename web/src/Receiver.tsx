import {useEffect,useLayoutEffect,useRef,useState,type ReactNode} from "react"
import {flushSync} from "react-dom"
import {ShieldCheck} from "lucide-react"
import {Btn,Empty,api,call,can,errText,useApp,type Obj} from "./lib"

type Removal={id:string,seq:number,ref:string,slot:string,kind:string,instruction:string,version:number}
type PacketScope={task:string,revision:number,slot:string,copy?:string}
let editor:PacketScope|undefined
let visibleTask:Pick<PacketScope,"task"|"revision">|undefined

export function useVisibleTask(task?:string,revision?:number){
  useLayoutEffect(()=>{
    if(!task||!revision)return
    const scope={task,revision}
    visibleTask=scope
    return ()=>{if(visibleTask===scope)visibleTask=undefined}
  },[task,revision])
}

// A single foreground editor can own one of two slots on this tab. Do not
// persist its text, attachments, or the task material in browser storage.
export function usePacketScope(task:string,revision:number,slot:string,copy?:string){
  useLayoutEffect(()=>{
    const scope={task,revision,slot,copy}
    editor=scope
    return ()=>{if(editor===scope)editor=undefined}
  },[task,revision,slot,copy])
}
function affectsJob(cmd:Removal,job:string|null){
  const taskMemory=cmd.kind==="task_memory"&&cmd.ref===job+"_"+cmd.version+"_"+cmd.slot
  if(!taskMemory&&cmd.ref!==job)return false
  if(visibleTask?.task===job&&visibleTask.revision!==cmd.version)return false
  if(!editor||editor.task!==job)return true
  if(editor.revision!==cmd.version)return false
  if(taskMemory)return editor.slot===cmd.slot
  if(cmd.kind!=="packet")return true
  return editor.slot===cmd.slot&&(!editor.copy||editor.copy===cmd.id)
}
let current="",generation=0
const live=()=>navigator.onLine&&current.length===64
function randomID(){
  return [...crypto.getRandomValues(new Uint8Array(32))].map(b=>b.toString(16).padStart(2,"0")).join("")
}
function receiverFor(uid:string){
  const k="edone.receiver."+uid
  try{
    let v=sessionStorage.getItem(k)
    if(!v||!/^[0-9a-f]{64}$/.test(v)||window.opener){
      v=randomID()
      sessionStorage.setItem(k,v)
    }
    return v
  }catch{return randomID()}
}

// A download, hash or write can finish after the view has closed or been
// removed. Capture both lifetimes before starting any of these operations.
export function useOperationGuard(){
  const life=useRef(0)
  useLayoutEffect(()=>()=>{life.current++},[])
  return ()=>{
    const epoch=generation, mounted=life.current
    return ()=>navigator.onLine&&generation===epoch&&life.current===mounted
  }
}

// No content in storage. Reject replies that completed after a remove, disconnect or unmount.
export async function managedRead<T=Obj>(name:string,params:Obj,key?:string){
  const epoch=generation
  if(!navigator.onLine)throw new Error("离线时暂停读取交接。")
  if(!live()&&["collab.packet","collab.claim","memory.preview"].includes(name))throw new Error("请先为本机启用移除指令和回执权限。")
  const payload=live()?{...params,receiver:current}:params
  const data=await api<T>("/tools/"+name,payload,true,key)
  if(generation!==epoch||!navigator.onLine)throw new Error("工作上下文已变化，请重新打开。")
  return data
}

export default function Receiver({children}:{children:ReactNode}){
  const {me}=useApp()
  const capable=can(me,"context.pending")&&can(me,"context.receipt")
  const [sink]=useState(()=>receiverFor(me.id))
  const [ready,setReady]=useState(false),[problem,fail]=useState(""),[round,refresh]=useState(0)
  const [notice,notify]=useState("")
  useEffect(()=>{
    if(!capable)return
    let disposed=false,busy=false,connection=0
    const freeze=()=>{
      generation++
      current=""
      flushSync(()=>setReady(false))
    }
    const offline=()=>{
      connection++
      freeze()
      fail("连接已断开，已暂停交接。重新连接后先检查撤回指令。")
    }
    async function sync(){
      if(disposed||busy||!navigator.onLine)return
      busy=true
      const run=connection
      try{
        let count=0,after=0,failed=0,paused=false
        for(;;){
          const p=await call<{items:Removal[],next:number|null}>("context.pending",{receiver:sink,after})
          if(disposed||run!==connection)return
          const url=new URL(location.href)
          const ref=url.searchParams.get("ref"),job=url.searchParams.get("job")
          const closeRef=ref&&p.items.some(cmd=>cmd.ref===ref)
          if(!paused&&(closeRef||p.items.some(cmd=>affectsJob(cmd,job)))){
            freeze()
            paused=true
            if(closeRef){
              url.searchParams.delete("ref")
              url.searchParams.set("view","incoming")
              history.replaceState({},"",url)
            }
          }
          // Close local access before waiting for any receipt. Each copy
          // progresses independently, even when an earlier one will be retried.
          const batch=p.items.map(cmd=>{
            let blocked=false
            if(cmd.kind==="packet"){
              try{
                const key=["edone","lease",me.id,cmd.ref,cmd.slot].join(".")
                if(sessionStorage.getItem(key)?.split(".")[1]===cmd.id)sessionStorage.removeItem(key)
              }catch{blocked=true}
            }
            return {cmd,blocked}
          })
          for(const {cmd,blocked} of batch){
            if(disposed||run!==connection)return
            const data={receiver:sink,id:cmd.id,seq:cmd.seq,generation:"browser_"+cmd.id}
            try{
              await call("context.receipt",{...data,status:"received"})
              if(disposed||run!==connection)return
              if(blocked){
                await call("context.receipt",{...data,status:"blocked",residual:"io_error"})
                failed++
              }else{
                await call("context.receipt",{...data,status:"removed",residual:"external_history",cleared:1})
                count++
              }
            }catch{failed++}
          }
          if(p.next==null)break
          if(p.next<=after)throw Error("移除指令页码没有更新。")
          after=p.next
        }
        if(disposed||run!==connection||!navigator.onLine)return
        if(count||failed)notify("已收到 "+(count+failed)+" 条移除指令。已清理 "+count+" 份受管副本。"+
          (failed?failed+" 份清理或回执待重试，请检查站点存储及连接。":"")+"已导出文件与外部模型历史需另行核实。")
        if(failed&&paused)throw Error("部分移除指令尚未确认，将自动重试。")
        current=sink
        fail("")
        setReady(true)
      }catch(err){
        if(!disposed&&run===connection){
          freeze()
          fail("无法核实移除指令，已暂停读取。"+errText(err))
        }
      }finally{busy=false}
    }
    const timer=window.setInterval(sync,4000)
    window.addEventListener("offline",offline)
    window.addEventListener("online",sync)
    window.addEventListener("focus",sync)
    window.addEventListener("pageshow",sync)
    if(navigator.onLine)void sync()
    else fail("离线时无法核对当前授权。")
    return ()=>{
      disposed=true;generation++;current=""
      clearInterval(timer)
      window.removeEventListener("offline",offline)
      window.removeEventListener("online",sync)
      window.removeEventListener("focus",sync)
      window.removeEventListener("pageshow",sync)
    }
  },[sink,me.id,capable,round])
  if(!capable)return <><p role="status">当前账号缺少移除回执权限。请勿在此端打开要求可撤回的资料。</p>{children}</>
  if(problem)return <Empty title="交接已暂停" hint={problem} action={<Btn onClick={()=>refresh(n=>n+1)}>重新核对</Btn>}/>
  if(!ready)return <div className="loading" role="status">正在核对接收端状态…</div>
  return <>
    {notice&&<div role="status" className="co-notice"><ShieldCheck size={16}/> {notice} <Btn tone="quiet" onClick={()=>notify("")}>知道了</Btn></div>}
    {children}
  </>
}
