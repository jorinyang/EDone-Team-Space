import {Download} from "lucide-react"
import {Btn,CopyBtn,Mono} from "./lib"

const variable="EDONE_MCP_TOKEN"
export function CodexSetup({url}:{url:string}){
  const config=['[mcp_servers.edone]','url = "'+url+'"','bearer_token_env_var = "'+variable+'"',''].join('\n')
  function download(){
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([config],{type:'text/plain;charset=utf-8'}))
    link.download="edone-config.toml"
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),1000)
  }
  return <div className="stack codex-config">
    <div className="note"><b>已安装插件的用户</b>　如果返回 401，请打开原插件的连接设置，更新 API 密钥并重连。这里只填个人令牌原值，不含 Bearer、引号或 JSON。插件与下方独立配置分别授权。</div>
    <details className="disclosure"><summary>Windows 本机接入与恢复</summary>
      <p>使用 Python 3.11 以上版本。下载并完整解压到固定位置，运行 Codex-Personal-Check.cmd。使用个人授权时运行 Codex-Personal-Connect.cmd，输入自己的令牌。助手验证成功后在个人配置中新增 edone_local，原插件保留。选择新入口，不要重复提交相同操作。</p>
      <p>需要恢复时，运行 Codex-Personal-Restore.cmd。令牌由当前 Windows 账号加密保存，恢复只清理助手使用的这一份。如需撤销令牌，请到已授权应用中操作。</p>
      <a className="link" href="/files/bridge/edone" download>下载本地接入包</a>
    </details>
    <div className="stack tight">
      <h3>1　保存个人令牌</h3>
      <p className="soft-text">在运行 Codex 的设备或云端工作区添加环境变量。变量名固定，值从「个人令牌」生成时单独复制。</p>
      <div className="setup-cell">
        <div><small>变量名 · 保持原样</small><code>{variable}</code></div>
        <CopyBtn text={variable} label="复制变量名"/>
      </div>
      <div className="setup-cell"><div><small>变量值 · 保密</small><span>使用自己的令牌，仅填原值，无需引号或 Bearer 前缀。</span></div></div>
      <details className="disclosure"><summary>如何设置环境变量</summary>
        <div className="stack tight">
          <p>Windows 桌面端可在系统设置中搜索「编辑账户的环境变量」，在用户变量里新建或更新。完全退出 Codex 后重新启动。共用电脑优先使用个人系统账号和凭据管理器。</p>
          <p>云端客户端请在对应工作区的密钥管理里设置同名变量，确认 MCP 进程可以读取。不要复制到聊天框。</p>
          <p>仅在本次终端启动 Codex 时，可用以下命令隐藏输入。运行后在提示处粘贴令牌并按回车。</p>
          <small>PowerShell</small>
          <Mono copy value={'$env:EDONE_MCP_TOKEN = [System.Net.NetworkCredential]::new("", (Read-Host "EDone token" -AsSecureString)).Password'}/>
          <small>Bash</small>
          <Mono copy value={'read -rs -p "EDone token: " EDONE_MCP_TOKEN && export EDONE_MCP_TOKEN && echo'}/>
        </div>
      </details>
    </div>
    <div className="stack tight">
      <h3>2　复制配置到 config.toml</h3>
      <p>下方整段原样复制。<code>bearer_token_env_var</code> 只填变量名，保留英文半角双引号。不要把令牌填入配置。</p>
      <Mono value={config} copy/>
      <div className="actions"><Btn icon={Download} onClick={download}>下载 TOML 片段</Btn><small>只含地址和变量名</small></div>
      <small>如果已有 [mcp_servers.edone]，请更新原段落。请勿用片段覆盖整个配置文件。</small>
      <details className="disclosure"><summary>也可直接用 Codex CLI 添加</summary><div className="stack tight">
        <p>已设置环境变量时，使用这条无引号的命令即可。与上面的手动配置二选一。</p>
        <Mono copy value={'codex mcp add edone --url '+url+' --bearer-token-env-var '+variable}/>
      </div></details>
    </div>
    <div className="stack tight">
      <h3>3　重启并验证</h3>
      <p className="soft-text">重启客户端，刷新工具列表。{url.endsWith('/full')?'完整模式会按个人权限显示业务工具。':'按需模式先出现 edone.catalog 和 edone.describe，按授权提供读取或写入入口。'}</p>
      <details className="disclosure"><summary>排查认证失败与格式错误</summary>
        <div className="stack tight">
          <p>遇到 401，请核对变量名拼写、令牌有效期，以及客户端进程是否能读取新值。新生成令牌后仅需替换变量值。</p>
          <p>遇到 TOML 解析错误，请用上方下载的原始片段替换该段。聊天软件或输入法有时会改写英文引号。</p>
          <p>若曾把令牌发到聊天、截图或共享文件中，请先在「个人令牌」重新生成，再更新客户端。</p>
        </div>
      </details>
    </div>
  </div>
}
