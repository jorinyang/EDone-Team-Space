import {useState} from "react"
import {BookOpen,ChevronLeft,ChevronRight,RefreshCw} from "lucide-react"
import {Btn,errText,linkTo,type Obj,useDebounce,useLoad,useTool} from "./lib"
import {hex,short,type Selection} from "./co"
import {managedRead} from "./Receiver"

const pageSize=8
function More({offset,change,next}:{offset:number,change:(n:number)=>void,next?:number|null}){
  if(!offset&&next==null)return null
  return <div className="co-tools">
    <Btn type="button" icon={ChevronLeft} disabled={!offset} onClick={()=>change(offset-pageSize)}>上一页</Btn>
    <small>第 {1+offset/pageSize} 页</small>
    <Btn type="button" icon={ChevronRight} disabled={next==null} onClick={()=>change(next!)}>下一页</Btn>
  </div>
}

function BookList({choose}:{choose:(v:Selection)=>void}){
  const [offset,page]=useState(0),[name,set]=useState("")
  const q=useDebounce(name)
  const list=useTool("memory.books",{q,offset,limit:pageSize})
  return <div className="co-form">
    <input type="search" aria-label="查找本人记忆册" placeholder="查找本人记忆册"
      value={name} onChange={e=>{set(e.target.value);page(0)}}/>
    {list.error?<p role="alert" className="co-error">{list.error}</p>:list.loading?<small>正在查找…</small>:<>
      {list.data?.items?.map((book:Obj)=><div className="co-row" key={book.id}>
        <span><b>{book.title}</b>　<small>第 {book.head} 版</small></span>
        {book.saved===book.head&&!book.unavailable?
          <Btn type="button" onClick={()=>choose({id:book.id,head:book.head,parts:[]})}>选用此册</Btn>:
          <a className="link" target="_blank" rel="noreferrer" href={linkTo("work",{tab:"memory",ref:book.id})}>查看并整理</a>}
      </div>)}
      {list.data?.items?.length===0&&<small>未找到可选记忆册。可以先在「文件记忆」中新建。</small>}
      <More offset={offset} change={page} next={list.data?.next}/>
    </>}
  </div>
}

function PartList({selected:s,choose}:{selected:Selection,choose:(v?:Selection)=>void}){
  const [offset,page]=useState(0)
  const q=useLoad(()=>managedRead("memory.index",{id:s.id,offset,limit:pageSize,head:s.head,saved:s.head}),[s.id,s.head,offset])
  const book=q.data
  return <div className="co-form">
    <div className="co-row"><b>{book?.title} · 第 {s.head} 版</b>
      <Btn type="button" onClick={()=>choose()}>移除此册</Btn></div>
    {q.error?<p className="co-error" role="alert">{q.error} 请移除此册后重新选择。</p>:
     q.loading?<small>正在核对版本…</small>:book&&<>
      <small>已选 {s.parts.length} / 24 段{s.parts.length>0?" · 第 "+s.parts.join("、")+" 段":""}。目标和全部有效纠偏、约束会一起交接。</small>
      {book.items.map((p:Obj)=><label className="co-check" key={p.part}>
        <input type="checkbox" aria-label={"引用记忆第 "+p.part+" 段"} checked={s.parts.includes(p.part)}
          disabled={!s.parts.includes(p.part)&&s.parts.length>=24} onChange={e=>choose({...s,parts:e.target.checked?
            [...s.parts,p.part].sort((a,b)=>a-b):s.parts.filter(n=>n!==p.part)})}/>
        <span>第 {p.part} 段　{p.caption}</span>
      </label>)}
      <More offset={offset} change={page} next={book.next}/>
    </>}
  </div>
}

export function MemoryPicker({selected,choose}:{selected?:Selection|null,choose:(s?:Selection)=>void}){
  const [opened,show]=useState(!!selected)
  return <details className="co-panel" open={opened} onToggle={e=>show(e.currentTarget.open)}>
    <summary>引用文件记忆　{selected?selected.parts.length+" 段":"选填"}</summary>
    {opened&&<div className="co-space">
      {selected?<PartList selected={selected} choose={choose}/>:<BookList choose={choose}/>}
    </div>}
  </details>
}

const labels:Record<string,string>={goal:"原始目标",constraint:"约束",correction:"纠偏"}
function MemoryPart({part:p,index:m}:{part:Obj,index:Obj}){
  const [body,set]=useState<string>(),[busy,wait]=useState(false),[error,fail]=useState("")
  async function read(){
    if(busy)return
    wait(true);fail("")
    try{
      const r=await managedRead("memory.section",{id:m.id,head:m.head,part:p.part,sha:p.sha})
      if(r.id!==m.id||r.head!==m.head||r.part!==p.part||r.next!==null||await hex(r.body)!==p.sha)
        throw Error("文件段与委派时不符，请重新核对。")
      set(r.body)
    }catch(e){fail(errText(e))}finally{wait(false)}
  }
  const text=p.text??body
  return <div className="co-memory-part">
    <div className="co-row">
      <b>第 {p.part} 段　{p.caption}</b>
      {!p.text&&<Btn type="button" icon={body?RefreshCw:BookOpen} loading={busy}
        onClick={()=>body?set(undefined):void read()}>{body?"收起原文":"读取第 "+p.part+" 段"}</Btn>}
    </div>
    <small>{p.uri||"文件摘要 "+short(p.sha)}</small>
    {p.superseded?.length>0&&<p className="co-notice">第 {p.superseded.join("、")} 条已被替代，以常驻纠偏为准。</p>}
    {error&&<p className="co-error" role="alert">{error}</p>}
    {text&&<div className="co-memory-lines">{text.split("\n").map((line:string)=>{
      const item=JSON.parse(line)
      return <pre key={item.seq}>第 {item.seq} 条　{item.text}</pre>
    })}</div>}
  </div>
}

export function MemoryEvidence({index:m}:{index?:Obj}){
  if(!m)return null
  return <section className="co-panel co-form co-memory">
    <div className="co-row"><h3><BookOpen size={17}/> {m.title} · 第 {m.head} 版</h3>
      <small>文件记忆 · {m.parts.length} 段</small></div>
    <div className="co-memory-pins">
      {m.pins.map((p:Obj)=><p key={p.seq}><b>{labels[p.kind]} {p.replaces?"· 取代第 "+p.replaces+" 条":""}</b>　{p.text}</p>)}
    </div>
    {m.id?.startsWith("co_")&&<small>本轮只读引用　{m.id}</small>}
    {m.parts.map((p:Obj)=><MemoryPart key={[m.id,m.head,p.part,p.sha].join(".")} part={p} index={m}/>)}
  </section>
}
