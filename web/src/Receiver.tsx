import {useEffect,useState,type ReactNode} from "react"
import {flushSync} from "react-dom"
import {ShieldCheck} from "lucide-react"
import {Btn,Empty,api,call,can,errText,useApp,type Obj} from "./lib"

type Removal={id:string,seq:number,ref:string,slot:string,kind:string,instruction:string}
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
        let count=0,more=true
        while(more){
          const p=await call<{items:Removal[],next:number|null}>("context.pending",{receiver:sink})
          if(disposed||run!==connection)return
          if(p.items.length){
            const url=new URL(location.href)
            const ref=url.searchParams.get("ref"),job=url.searchParams.get("job")
            if(p.items.some(cmd=>cmd.ref===ref||cmd.ref===job)){
              freeze()
              if(ref){
                url.searchParams.delete("ref")
                url.searchParams.set("view","incoming")
                history.replaceState({},"",url)
              }
            }
            for(const cmd of p.items){
              const data={receiver:sink,id:cmd.id,seq:cmd.seq,generation:"browser_"+cmd.id}
              await call("context.receipt",{...data,status:"received"})
              if(disposed||run!==connection)return
              try{
                if(cmd.kind==="packet"){
                  const key=["edone","lease",me.id,cmd.ref,cmd.slot].join(".")
                  if(sessionStorage.getItem(key)?.split(".")[1]===cmd.id)sessionStorage.removeItem(key)
                }
              }catch{
                await call("context.receipt",{...data,status:"blocked",residual:"io_error"})
                throw new Error("未能清理本地交接记录，请核对浏览器站点存储。")
              }
              await call("context.receipt",{...data,status:"removed",residual:"external_history",cleared:1})
              count++
            }
          }
          more=p.next!==null
        }
        if(disposed||run!==connection||!navigator.onLine)return
        if(count)notify("已收到 "+count+" 条移除指令。已清空本页受影响的工作上下文，旧会话不能继续使用。已导出的副本需另行处理。")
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
