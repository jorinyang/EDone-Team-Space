import {api,call, type Obj} from './lib'
import {managedRead} from './Receiver'

export type Host="DSH"|"Codex"|"Claude Code"|"manual"
export type Slot="proposal"|"demo"
export type View="session"|"context"|"creation"|"tasks"
export type Member={id:string,name:string,lead:boolean,review:boolean,work:boolean}
export type Assignment={actor:string,host:Host,deliverable:string}
export type Doc={id:string,part:number,sha?:string,text?:string}
export type Correction={by:number,previous:number,resolution:string}
export type Selection={id:string,head:number,parts:number[]}
export type Goal={memory?:Selection|null,rework?:string,validate_first?:boolean,project:string,title:string,purpose:string,source:string,version:number,sha:string,
  include:number[],corrections:Correction[],knowledge:Doc[],proposal:Assignment,demo:Assignment,
  reviewer:string,expires:number,budget:number,parallel:number,files:boolean,progress:number|null,
  review_export:boolean,required_terms:string[],task?:string,previous?:number}
export type Statement={kind:string,text:string,seq:number,required:boolean,source_version?:number}
export type Source={id:string,version:number,title:string,sha:string,agent:string,device:string,mine:boolean,
  published:number|null,events:Statement[],parent?:string,process?:Obj}
export type Receipt={validates?:{id:string,sha:string},basis:string,projection:string,included:number[],omitted:number[],pins:string[],bytes:number,
  before:number,meter:Obj,attempt:number,task:string,revision:number,slot:Slot}
export type Entry={waiting_first?:boolean,upstream_stopped?:boolean,slot:Slot,mine:boolean,actor:string,status:string,host:Host,deliverable:string,detached:boolean,stopped?:boolean,
  attempt:number,resumable?:boolean,issue?:string,receipt?:Receipt,target?:string,device?:string,run?:string,native?:string,seq?:number,
  updated?:number,lease?:number,expired?:boolean,used?:number,content?:string,meta?:Obj,sha?:string,output?:string,withdrawn?:boolean}
export type TaskRow={id:string,project:string,project_title:string,title:string,owner:string,reviewer:string,
  role:"worker"|"owner"|"reviewer",updated:number,expires:number,revision:number,state:string,effective:string,display?:string,inactive?:boolean}
export type Task=TaskRow&{memory?:Obj,validate_first?:boolean,rework?:string,needs_rework?:boolean,people?:Record<string,Member>,source?:Obj,basis:string,evidence?:Obj,required_terms?:string[],
  selected?:Statement[],knowledge?:Doc[],purpose?:string,reason?:string,events:Obj[],draft?:Goal,parallel:number,
  review_export?:boolean,changes?:string[],files:boolean,progress:number|null,seal?:string,slots:Entry[],issues:string[],expenses:Obj,budget:number,
  revisions?:Obj[],decision?:Obj,review?:Obj,action?:Obj,server_time:number,enabled:boolean}
export type Page<T>={total:number,items:T[]}
export const hosts:Host[]=["Claude Code","Codex","DSH","manual"]
export const hostName=(value:string)=>value==="manual"?"人工交付":value
export const roles:Record<string,string>={owner:"负责人",reviewer:"独立复核",worker:"执行者",proposal:"第一项",demo:"第二项"}
export const states:Record<string,string>={
  partial_stop:"部分停止",execution_stopped:"执行已停止",action_cancelled:"已取消执行",
  active:"执行中",review:"待复核",waiting:"待验收",returned:"已退回",revoked:"已撤回",approved:"待执行",
  archived:"已归档",blocked:"已阻断",offered:"待领取",running:"执行中",waiting_input:"等候输入",
  uncertain:"待核实",released:"已释放",cancelled:"已取消",submitted:"已交付",pending:"待处理",
  review_returned:"复核退回",withdrawn:"已撤回",rejected:"已拒绝",expired:"已到期",paused:"已暂停"}
export const actions:Record<string,string>={model_start:"登记模型启动",issued:"发起委派",claimed:"领取并核对依据",submitted:"提交成果",reviewed:"独立复核通过",
  memory_changed:"记忆册变更，收回关联委派",execution_stopped:"停止本项执行，保留阅读权限",action_cancelled:"取消已批准的操作",
  reviewed_by:"核对人",approved:"负责人批准",returned:"负责人退回",review_returned:"复核退回",archived:"完成验收并归档",revoked:"收回任务授权",
  replaced:"新修订取代本轮",released:"确认旧设备已停止",detached:"剥离单项引用",uncertain:"结果待核实",withdrawn:"提交者撤回成果",
  lesson_proposed:"提交复盘候选",lesson_approved:"复盘通过审核",lesson_rejected:"复盘未通过",lesson_withdrawn:"撤回复盘",
  permissions_changed:"成员权限变化",project_changed:"项目授权变化",waiting_input:"等候补充",running:"继续执行",cancelled:"取消执行"}
export const kinds:Record<string,string>={user:"用户原话",assistant:"可见答复",correction:"纠偏",milestone:"阶段成果",constraint:"约束",
  decision:"决策",failure:"失败记录",next:"下一步",attempt:"尝试",result:"结果",handoff:"交接说明"}
export const mandatory=["user","correction","decision","constraint","failure","next"]
export const co=<T=any,>(method:string,args:Obj={},requestKey?:string)=>
  ["get","packet","claim"].includes(method)?managedRead<T>("collab."+method,args,requestKey):
    api<T>("/tools/collab."+method,args,true,requestKey)
export const ticket=(actor:string,id:string,slot:Slot)=>["edone","lease",actor,id,slot].join(".")
export function readTask(id:string,actor:string){
  const handles:Partial<Record<Slot,string>>={}
  try{
    for(const slot of ["proposal","demo"] as Slot[]){
      const secret=sessionStorage.getItem(ticket(actor,id,slot))?.split(".")[0]
      if(secret&&/^[A-Za-z0-9_-]{20,96}$/.test(secret))handles[slot]=secret
    }
  }catch{/* If storage is disabled the workspace is still readable. */}
  return co<Task>("get",{id,handles})
}
export const keyOf=(task:Task)=>({id:task.id,revision:task.revision})
export const short=(s?:string)=>s?s.slice(0,12):"—"
export const stamp=()=>Math.floor(Date.now()/1000)
export const hex=async (data:string|ArrayBuffer)=>{
  const result=await crypto.subtle.digest("SHA-256",typeof data==="string"?new TextEncoder().encode(data):data)
  return Array.from(new Uint8Array(result),b=>b.toString(16).padStart(2,"0")).join("")
}

export async function readSource(id:string,version?:number):Promise<Source>{
  let cursor=0, raw="", doc:Obj|undefined
  const rows:Statement[]=[]
  do{
    const page:Obj=await call("session.get",{id,version,offset:cursor,limit:120000,view:"events"})
    if(!doc)doc=page
    if(page.id!==id||page.version!==doc.version||page.sha!==doc.sha||page.length!==doc.length)
      throw Error("会话在加载期间发生了变化，请重新选择")
    if(page.events){
      for(const e of page.events){
        if(e.offset===0&&e.seq===rows.length+1)rows.push({seq:e.seq,kind:e.kind,text:"",required:mandatory.includes(e.kind),source_version:e.source_version})
        const row=rows[e.seq-1]
        if(!row||row.kind!==e.kind||row.source_version!==e.source_version||Array.from(row.text).length!==e.offset)
          throw Error("会话片段不连续，请重新加载")
        row.text+=e.text
        if(!e.continued&&Array.from(row.text).length!==e.length)throw Error("会话片段长度不符")
      }
    }else raw+=page.body
    if(page.next==null)break
    if(page.next<=cursor||page.next>page.length)throw Error("会话分页异常")
    cursor=page.next
  }while(true)
  if(!rows.length){
    if(!raw||await hex(raw)!==doc.sha)throw Error("交接说明不完整，请重新读取")
    rows.push({seq:1,kind:"handoff",text:raw,required:true})
  }else if(rows.reduce((n,e)=>n+Array.from(e.text).length,0)!==doc.length)throw Error("缺少部分会话，请重新加载")
  if(!rows.some(x=>x.required))rows[0].required=true
  return {...doc,events:rows} as Source
}
export function download(bytes:BlobPart,name:string,type="application/octet-stream"){
  const url=URL.createObjectURL(new Blob([bytes],{type}))
  const a=document.createElement("a")
  a.href=url;a.download=name;a.click()
  setTimeout(()=>URL.revokeObjectURL(url),2000)
}
export async function getFile(t:Task,entry:Entry,file:Obj,current:()=>boolean){
  const all=new Uint8Array(file.size)
  let offset=0
  do{
    const part=await co("file",{...keyOf(t),slot:entry.slot,file:file.id,offset})
    if(!current())return
    const bytes=Uint8Array.from(atob(part.base64),c=>c.charCodeAt(0))
    if(!bytes.length||part.sha!==file.sha||part.size!==file.size)throw Error("附件已变化")
    all.set(bytes,offset);offset+=bytes.length
    if(part.next==null)break
    if(part.next!==offset)throw Error("附件分块不连续")
  }while(offset<all.length)
  if(offset!==all.length||await hex(all.buffer)!==file.sha)throw Error("附件校验未通过")
  if(current())download(all.buffer,file.filename)
}
