import {useState} from "react"
import {ArrowRight,CheckCircle2,Download,Fingerprint,Monitor,TerminalSquare} from "lucide-react"
import {Btn,CopyBtn,Mono,Obj,Status} from "./lib"

const names:Record<string,string>={qwen:"千问办公",buddy:"WorkBuddy",codex:"Codex",claude:"Claude Code",hermes:"Hermes",claw:"OpenClaw",dsh:"DeepSeek Harness",generic:"其他客户端"}
type Recipe={hint:string,cli?:string,config:Obj|string,format?:string}
function recipe(client:string,url:string):Recipe{
  const remote={type:"http",url}
  const standard={mcpServers:{edone:remote}}
  switch(client){
    case "qwen":return {
      hint:"打开「技能 · 扩展」里的连接器，添加自定义 MCP 服务。选择 Streamable HTTP，粘贴地址并使用 OAuth。企业连接器可选 MCP OAuth 2.1 动态注册。导入后若没有登录入口，请改用手动配置或本地桥接。",
      config:{mcpServers:{edone:{type:"streamable-http",url}}}}
    case "buddy":return {
      hint:"在「专家技能 · 连接器」中添加自定义 HTTP 服务，导入配置并点击连接。按提示在浏览器授权。若已有同名连接，先编辑原有项，移除原先的 Authorization 请求头。",
      config:standard}
    case "codex":return {
      hint:"在终端运行命令，或将下方片段合并到 ~/.codex/config.toml 后运行登录命令。已有 edone 配置时只编辑原段，移除旧的令牌变量和认证请求头。桌面端可从 MCP 设置中登录。",
      cli:"codex mcp add edone --url "+url+"\ncodex mcp login edone",
      format:"TOML",config:'[mcp_servers.edone]\nurl = "'+url+'"\n'}
    case "claude":return {
      hint:"运行命令后，在 Claude Code 中输入 /mcp，选择 edone 并完成身份验证。使用 .mcp.json 时先检查项目目录是否可信。",
      cli:"claude mcp add --transport http --scope user edone "+url,config:standard}
    case "hermes":return {
      hint:"用命令添加服务，或把片段合并到 Hermes 的 config.yaml。若已有配置，可运行 hermes mcp login edone 重新授权。",
      cli:"hermes mcp add edone --url "+url+" --auth oauth",format:"YAML",
      config:'mcp_servers:\n  edone:\n    url: "'+url+'"\n    auth: oauth\n'}
    case "claw":return {
      hint:"将 JSON 合并到 OpenClaw 配置，确认 Gateway 正在运行，再执行下列登录与探测命令。共享网关可能共用同一个授权账号，个人资料请使用独立实例。",
      cli:"openclaw mcp login edone\nopenclaw mcp probe edone",
      config:{mcp:{servers:{edone:{url,transport:"streamable-http",auth:"oauth"}}}}}
    case "dsh":return {
      hint:"在启用了凭据提供方和 MCP 管理器的版本中，将片段合并到管理器的 config.servers，保留其他条目。到连接器或插件账号页发起授权。仅有探测按钮的版本可使用本地桥接。",
      format:"YAML",config:'edone:\n  transport: streamable-http\n  url: "'+url+'"\n  enabled: true\n  oauth:\n    credentialKey: mcp-client/edone\n'}
    default:return {hint:"选择远程 Streamable HTTP，粘贴地址，使用 OAuth 2.1 和动态客户端注册。没有浏览器登录功能时，请选择本地桥接或个人令牌。",config:standard}
  }
}
function Discover({url}:{url:string}){
  const [phase,P]=useState("")
  async function check(){
    P("loading")
    try{
      const r=await fetch("/.well-known/oauth-protected-resource"+new URL(url).pathname,{credentials:"omit",redirect:"error",cache:"no-store",signal:AbortSignal.timeout(9000)})
      const m=await r.json()
      P(r.ok&&m.resource===url&&m.authorization_servers?.includes("https://auth.team.example.test")?"ready":"wrong")
    }catch{P("failed")}
  }
  return <div className="oauth-test">
    <Btn className="sm" icon={Monitor} onClick={check} loading={phase==="loading"}>检查浏览器连接</Btn>
    <span role="status" className="row">
      {phase==="ready"?<><CheckCircle2 size={16}/>此浏览器已发现授权服务。请在目标客户端完成登录。</>:phase==="wrong"?"入口返回了其他服务的信息，请核对网址。":phase==="failed"?"发现请求未完成。请检查网络、证书和域名备案状态。":"仅查公开配置，不会使用个人令牌。"}
    </span>
  </div>
}
export function OAuthSetup({url}:{url:string}){
  const [client,C]=useState("qwen")
  const selected=recipe(client,url)
  const source=typeof selected.config==="string"?selected.config:JSON.stringify(selected.config,null,2)
  const format=selected.format||"JSON"
  const launcher=!url.endsWith("/full")&&(client==="qwen"?"QwenWork":client==="buddy"?"WorkBuddy":"")
  function download(){
    const a=document.createElement("a")
    a.download="edone-"+client+"."+format.toLowerCase()
    a.href=URL.createObjectURL(new Blob([source.trimEnd()+"\n"],{type:"text/plain;charset=utf-8"}))
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  return <section className="oauth-guide stack">
    <div className="oauth-connect">
      <div className="spread wrap">
        <span className="row"><Fingerprint size={18}/><b>使用钉钉登录</b></span>
        <Status tone="green">配置不包含密钥</Status>
      </div>
      <div className="oauth-intro">
        <span>添加服务</span><ArrowRight size={15}/><span>浏览器登录</span><ArrowRight size={15}/><span>勾选工具</span>
      </div>
      <div className="row wrap"><code>{url}</code><CopyBtn text={url} label="复制地址" className="sm"/></div>
    </div>
    <div className="stack tight">
      <label className="spread wrap">
        <b>选择客户端</b>
        <select aria-label="OAuth 客户端" value={client} onChange={e=>C(e.currentTarget.value)}>
          {Object.entries(names).map(([k,v])=><option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      <p>{selected.hint}</p>
      {selected.cli&&<div className="oauth-cli"><Mono value={selected.cli} copy/></div>}
      <div className="spread wrap"><b>{names[client]} · {format}</b><div className="actions">
        <CopyBtn key={client+url} text={source} label={"复制 "+format}/>
        <Btn icon={Download} onClick={download}>{"下载 "+format}</Btn>
      </div></div>
      <div className="oauth-source"><Mono value={source}/></div>
      <small>同一连接只使用一种认证方式。切换加载方式后，入口随之变化，需要重新授权。</small>
    </div>
    <details className="disclosure oauth-local" open={client==="qwen"||client==="buddy"}>
      <summary>桌面客户端也可以通过本机桥接登录</summary>
      <div className="stack tight">
        <p>适合无法直接打开 OAuth 登录页、仅支持专用回调协议或仅支持 stdio 的版本。需要 Python 3.10 或以上。</p>
        <a className="link" href="/files/bridge/edone" download><Download size={15}/>下载桥接包</a>
        {launcher&&<>
          <p><strong>Windows 快捷连接</strong>　完整解压到固定目录。双击 <code>{launcher}-Check.cmd</code> 检查网络和当前配置。通过后退出{names[client]}，运行 <code>{launcher}-Connect.cmd</code>，按提示授权。</p>
          <small>验证成功后输入 OK，仅更新 edone。重新打开客户端，核对并信任该目录。要换回原配置，请退出客户端并运行 {launcher}-Restore.cmd。</small>
        </>}
        <p>手动配置时，在解压文件夹的终端中执行。第一条命令完成钉钉授权，第二条命令打印当前设备的 JSON。导入时只替换 edone 条目。</p>
        <Mono value={"python edone_bridge.py login --profile "+client+(url.endsWith("/full")?" --full":"")+"\npython edone_bridge.py config --profile "+client+(url.endsWith("/full")?" --full":"")} copy/>
        <small>不要把登录地址或密钥发给其他人。桥接使用相同的公网入口，域名被阻断时仍需先恢复网络接入。</small>
      </div>
    </details>
    <Discover key={url} url={url}/>
    <details className="disclosure"><summary>没有跳出登录页，或连接失败</summary>
      <div className="stack tight">
        <p><strong>ECONNRESET 或 TLS 握手失败</strong>　尚未进入登录环节。核对域名、当地网络、代理与备案状态。不要关闭证书验证。</p>
        {launcher&&<p><strong>Windows 个人令牌接入</strong>　完整解压<a href="/files/bridge/edone" download>本机接入包</a>。运行 {launcher}-Personal-Check.cmd 诊断，使用 {launcher}-Personal-Connect.cmd 验证并连接，{launcher}-Personal-Restore.cmd 恢复原条目。保留该文件夹。连接仍使用同一域名和 HTTPS 校验，无法消除备案限制。</p>}
        <p><strong>401</strong>　未登录时收到授权提示是正常的。已登录后仍报错，请移除旧请求头，再用同一入口重新授权。</p>
        <p><strong>403 或找不到工具</strong>　核对成员权限、连接授权和工具依赖。只读范围不会出现写入入口。</p>
        <p><strong>invalid_redirect_uri</strong>　客户端应回调本机监听地址。云端回调需要管理员核实并登记完整 HTTPS 地址。</p>
        <a className="link" href="/files/bridge/edone" download><TerminalSquare size={15}/>下载本地诊断工具</a>
        <Mono copy value="python edone_bridge.py doctor --check-filing"/>
      </div>
    </details>
  </section>
}
