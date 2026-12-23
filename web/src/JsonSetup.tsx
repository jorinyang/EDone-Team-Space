import {useState} from "react"
import {Check,Copy,Download,ShieldCheck} from "lucide-react"
import {Btn,CopyBtn,Mono,Tabs,useApp} from "./lib"

function makeJson(url:string,style:string,token?:string){
  const name=/\/mcp\/(contest|catering)$/.test(url)?"edone-"+url.split("/").pop():"edone"
  const key=token||(style==="vscode"?"${env:EDONE_MCP_TOKEN}":"${EDONE_MCP_TOKEN}")
  const descriptor={type:"http",url,headers:{Authorization:"Bearer "+key}}
  return JSON.stringify(style==="single"?descriptor:style==="vscode"?{servers:{[name]:descriptor}}:{mcpServers:{[name]:descriptor}},null,2)
}
function Format({style,choose}:{style:string,choose:(s:string)=>void}){
  return <label className="row wrap">
    <span>配置格式</span>
    <select aria-label="JSON 配置格式" value={style} onChange={e=>choose(e.target.value)}>
      <option value="standard">mcpServers · Claude Code 等</option>
      <option value="vscode">servers · VS Code</option>
      <option value="single">单个 HTTP 服务</option>
    </select>
  </label>
}
export function JsonSetup({url}:{url:string}){
  const [style,F]=useState("standard")
  const data=makeJson(url,style)
  function download(){
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([data+"\n"],{type:'application/json;charset=utf-8'}))
    link.download="edone-mcp.json"
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),1000)
  }
  return <div className="stack tight json-setup">
    <div className="spread wrap"><Format style={style} choose={F}/><div className="actions">
      <CopyBtn text={data} label="复制 JSON"/>
      <Btn icon={Download} onClick={download}>下载 JSON</Btn>
    </div></div>
    <Mono value={data}/>
    <p className="soft-text">这份配置只引用环境变量。请在客户端运行环境中将 <code>EDONE_MCP_TOKEN</code> 设为个人令牌，再导入配置。已有其他服务时，合并EDone这一项即可。</p>
    <div className="note">客户端不支持变量替换时，请在新建或重新生成令牌的弹窗中选择「复制含令牌 JSON」。仅保存到个人客户端，切勿转发或上传到仓库。</div>
  </div>
}

export function PersonalConfig({token,endpoint,suite}:{token:string,endpoint:string,suite?:string}){
  const [style,F]=useState("standard"),[full,D]=useState(false),[done,S]=useState(false)
  const {toast}=useApp()
  async function copy(){
    try{
      await navigator.clipboard.writeText(makeJson(suite?endpoint+"/"+suite:full?endpoint+"/full":endpoint,style,token))
      S(true);setTimeout(()=>S(false),2200)
    }catch{toast("未能访问剪贴板，请允许该站点复制后重试","err")}
  }
  return <details className="disclosure private-json">
    <summary>复制含令牌 JSON</summary>
    <div className="stack tight">
      <p className="warn">配置包含完整密钥，仅粘贴到本人的私有客户端。请勿发送聊天、截图或开启剪贴板共享。关闭弹窗后不能再从服务器取回。</p>
      <Format style={style} choose={s=>{F(s);S(false)}}/>
      {suite?<small>独立服务 · {endpoint}/{suite}</small>:<Tabs compact active={full?"full":"lazy"} choose={s=>{D(s==="full");S(false)}} items={[["lazy","按需加载"],["full","完整列表"]]}/> }
      <div className="row wrap"><Btn tone="primary" icon={done?Check:Copy} onClick={copy}>{done?"已复制到剪贴板":"复制含令牌 JSON"}</Btn></div>
      <small className="row"><ShieldCheck size={15}/>本页仅在点击时拼装，配置不写入网页存储。</small>
    </div>
  </details>
}
