import {useEffect,useState} from "react"
import {ArrowRight,Clock3,Fingerprint,Link2,ShieldCheck,TriangleAlert} from "lucide-react"
import {api,Btn,errText,Feedback,Me,Obj,param,Status,useLoad} from "./lib"
import {Brand} from "./Visuals"
import {ToolPicker} from "./ToolPicker"
import "./admin.css"

export default function Consent({me}:{me:Me}){
  const request=param("request")
  const data=useLoad<Obj>(()=>api("/oauth/consent?request="+encodeURIComponent(request)),[request])
  const [selected,S]=useState<string[]>([])
  const [own,W]=useState(false)
  const [busy,B]=useState("")
  const [err,E]=useState("")
  const [now,T]=useState(Date.now())
  const d=data.data
  const tools:Obj[]=d?.tools||[]
  const writes=tools.filter(t=>t.write&&selected.includes(t.name)).length
  const left=d?Math.max(0,Math.ceil(d.expires-now/1000)):0
  const address=d?new URL(d.callback):null
  useEffect(()=>{
    document.title="确认客户端授权 · EDone Team Space"
    const timer=setInterval(()=>T(Date.now()),1000)
    return ()=>clearInterval(timer)
  },[])
  async function act(approve:boolean){
    if(!d||!address||!left||busy||approve&&(!own||!selected.length))return
    B(approve?"approve":"deny");E("")
    try{
      const result=await api("/oauth/consent",{request,approve,tools:approve?selected:[]})
      const target=new URL(result.redirect)
      if(!["https:","http:"].includes(target.protocol)||target.origin!==address.origin||target.pathname!==address.pathname||target.hash)throw Error("客户端回调地址不匹配，请重新发起授权")
      location.replace(target.href)
    }catch(e){E(errText(e));B("")}
  }
  return <main className="oauth-sheet">
    <div className="spread wrap oauth-top"><Brand/><span><ShieldCheck size={16}/> MCP 授权</span></div>
    <section className="panel oauth-consent stack">
      <Feedback state={data}/>
      {d&&address&&<>
        <div className="spread wrap">
          <div className="oauth-pair" aria-hidden><span><Fingerprint size={22}/></span><Link2 size={16}/><span><img src="/brand/mark.svg" width="23" alt=""/></span></div>
          <span className="row muted"><Clock3 size={14}/>{left?Math.floor(left/60)+" 分 "+String(left%60).padStart(2,"0")+" 秒后失效":"本次请求已失效"}</span>
        </div>
        <header><h1>允许 <bdi>{d.name}</bdi> 连接EDone？</h1>
          <p>当前钉钉账号为 <strong>{me.name}</strong>。应用名称由对方填写，请核实下方回调地址。</p>
        </header>
        <div className="oauth-address">
          <span>{d.kind==="loopback"?"本机回调":"已登记回调"}</span><code>{address.origin}{address.pathname}{address.search}</code>
          <span>访问入口</span><code>{d.resource}</code>
          <span>授权时长</span><b>{d.duration>3600?"最长 30 天，可自动续签访问令牌":"1 小时，本次授权不自动刷新"}</b>
        </div>
        <div className="stack tight">
          <div className="spread wrap"><b>选择允许的操作</b><Status tone={writes?"amber":"green"}>读取 {selected.length-writes} 项 · 写入 {writes} 项</Status></div>
          <div className="actions">
            {[["文件交接与回执",["memory.incoming","memory.status","memory.index","memory.section","context.pending","context.receipt"]],["查找资料",["kb.stats","kb.search","kb.read","case.list","case.read"]],["接收交接",["session.list","session.get","context.inbox","context.pull","minutes.list","minutes.read"]]].map(([label,names])=>{
              const preset=tools.filter(t=>(!t.write||t.name==="context.receipt")&&names.includes(t.name)).map(t=>t.name)
              if(names.includes("context.receipt")&&preset.length!==names.length)return null
              return preset.length>0?<Btn key={String(label)} className="sm" onClick={()=>S(preset)}>{label}</Btn>:null
            })}
          </div>
          <ToolPicker tools={tools} selected={selected} change={S}/>
          {writes>0&&<p className="oauth-warn"><TriangleAlert size={16}/>已选工具包含写入操作，应用可按所选范围新增、修改或共享团队资料。</p>}
          {!tools.length&&<p>当前没有满足请求范围的工具，请联系管理员。</p>}
        </div>
        <label className="check"><input type="checkbox" checked={own} onChange={e=>W(e.currentTarget.checked)}/>我刚刚在自己的客户端发起了这次连接。</label>
        {err&&<p role="alert" className="warn">{err}</p>}
        {!left&&<p role="alert">请关闭此页，在客户端重新发起连接。</p>}
        <div className="oauth-choices">
          <Btn disabled={!left||!!busy} loading={busy==="deny"} onClick={()=>act(false)}>拒绝</Btn>
          <Btn tone="primary" icon={ArrowRight} disabled={!left||!!busy||!own||!selected.length} loading={busy==="approve"} onClick={()=>act(true)}>允许 {selected.length} 项操作</Btn>
        </div>
      </>}
    </section>
    <p className="muted oauth-foot">仅授权你本次勾选的工具。可随时在 <a href="/?tab=tokens" className="link">MCP 管理</a> 中撤销授权。</p>
  </main>
}
