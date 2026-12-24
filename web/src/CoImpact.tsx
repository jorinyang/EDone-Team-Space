import {useState} from "react"
import {Network} from "lucide-react"
import {Btn,linkTo,useLoad} from "./lib"
import {co,states,type TaskRow,type Page} from "./co"

type Linked=TaskRow&{source_version:number}
// The server only counts this viewer's own tasks. Even the source author
// cannot enumerate private projects using a shared note.
export default function CoImpact({source,version}:{source:string,version:number}){
  const [offset,set]=useState(0)
  const data=useLoad(()=>co<Page<Linked>>("impact",{source,offset,limit:5}),[source,offset,version])
  if(data.error)return <small>无法核对关联任务，变更前请先检查协作授权。<Btn tone="quiet" onClick={data.refresh}>重新检查</Btn></small>
  if(!data.data?.total)return null
  return <details className="note">
    <summary><Network size={15}/> 与我相关的协作 {data.data.total} 项 · 撤回或换版可能阻断验收</summary>
    <div className="stack">
      {data.data.items.map(row=><a key={row.id} className="link" href={linkTo("work",{tab:"collab",job:row.id})}>
        {row.title} · 引用 v{row.source_version}{row.source_version!==version?"（与当前查看版本不同）":""} · {states[row.effective]}</a>)}
      <small>仅显示当前账号可见的任务。新版本不会自动替换任务依据，需由负责人确认新修订。</small>
      {data.data.total>5&&<div className="row">
        <Btn onClick={()=>set(offset-5)} disabled={!offset||data.loading}>上一页</Btn>
        <Btn onClick={()=>set(offset+5)} disabled={offset+5>=data.data.total||data.loading}>下一页</Btn></div>}
    </div>
  </details>
}
