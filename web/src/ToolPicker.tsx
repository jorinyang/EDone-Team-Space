import {useState} from "react"
import {ChevronRight} from "lucide-react"
import {Obj,groups,SearchBox,Status} from "./lib"

export function ToolPicker({tools,selected,change}:{tools:Obj[],selected:string[],change:(v:string[])=>void}){
  const [term,V]=useState("")
  const filtered=tools.filter(t=>(t.name+t.description).toLowerCase().includes(term.toLowerCase()))
  const keys=[...new Set(filtered.map(t=>t.name.split('.')[0]))] as string[]
  function select(names:string[],add:boolean){change(add?Array.from(new Set([...selected,...names])):selected.filter(x=>!names.includes(x)))}
  return <div className="stack tight">
    <div className="spread wrap"><b>工具范围 · {selected.length} 项</b><div className="actions">
      <button type="button" className="link" onClick={()=>change(tools.filter(t=>!t.write).map(t=>t.name))}>只读工具</button>
      <button type="button" className="link" onClick={()=>change(tools.map(t=>t.name))}>全部可用</button>
      <button type="button" className="link" onClick={()=>change([])}>清除</button>
    </div></div>
    <SearchBox value={term} onChange={V} placeholder="筛选工具名称或用途"/>
    <div className="tool-picker">
      {keys.map(k=>{
        const entries=filtered.filter(t=>t.name.split('.')[0]===k)
        const chosen=entries.filter(t=>selected.includes(t.name))
        return <details key={k} open={term?true:undefined}>
          <summary><ChevronRight size={15}/><b>{groups[k]||k}</b>
            <small>{chosen.length} / {entries.length}</small>
            <button type="button" className="link" onClick={e=>{e.preventDefault();select(entries.map(t=>t.name),chosen.length!==entries.length)}}>{chosen.length===entries.length?"移除本组":"选择本组"}</button>
          </summary>
          {entries.map(r=><label className="check picker-line" key={r.name}>
            <input type="checkbox" checked={selected.includes(r.name)} onChange={e=>select([r.name],e.target.checked)}/>
            <span className="grow"><b>{r.name}</b><small>{r.description}</small></span><Status tone={r.write?'amber':''}>{r.write?'写入':'只读'}</Status>
          </label>)}
        </details>
      })}
    </div>
  </div>
}
