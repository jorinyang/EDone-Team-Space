import {useState} from "react"
import {api,Feedback,Mono,useLoad} from "./lib"

export function ToolInfo({name}:{name:string}){
  const info=useLoad(()=>api("/registry/"+encodeURIComponent(name)),[name])
  const d=info.data?.name===name?info.data:null
  return <div className="stack tight">
    <Feedback state={info}/>
    {d&&<>
      {d.note&&<p className="soft-text">{d.note}</p>}
      {d.permission?.notice&&<div className="warn">{d.permission.notice}</div>}
      {d.permission?.requires&&<small>还需授权　{d.permission.requires.join("、")}</small>}
      {d.invoke&&<><h3>按需调用</h3>
        <p>先用 <code>edone.describe</code> 加载 <code>{name}</code>，再将参数交给 <code>{d.invoke}</code>。下方是示例，提交前请替换为已核实的内容。</p>
        <Mono copy value={{name:d.invoke,arguments:{name,schema_id:d.schema_id,arguments:d.example}}}/>
      </>}
      <h3>参数定义</h3><Mono value={d.inputSchema} copy/>
    </>}
  </div>
}

export function ToolDisclosure({name}:{name:string}){
  const [open,S]=useState(false)
  return <details className="disclosure" onToggle={e=>S(e.currentTarget.open)}>
    <summary>查看参数格式</summary>
    {open&&<div className="schema"><ToolInfo key={name} name={name}/></div>}
  </details>
}
