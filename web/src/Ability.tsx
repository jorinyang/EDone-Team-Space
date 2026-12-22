import ComputeAssist from "./ComputeAssist"
import {Evidence,SkillReview} from "./SkillReview"
import {useState,useEffect} from 'react'
import {Archive,ArrowRight,ArrowUpRight,BookOpen,Box,Boxes,Check,CheckCircle2,ChevronRight,CloudDownload,Code2,Copy,Download,ExternalLink,File,FileText,Folder,FunctionSquare,Globe,Info,KeyRound,Layers3,Link2,Plus,Plug,PlugZap,Search,Server,ShieldCheck,Terminal,Trash2,Upload,UserRound,X} from 'lucide-react'
import {api,Btn,call,can,changeParams,cls,CopyBtn,Empty,External,Feedback,Field,formVals,IconBtn,linkTo,Markdown,Mono,Obj,param,publicPath,SearchBox,Sheet,Status,Tabs,textDate,useApp,useAction,useDebounce,useTool,Pager,fmt,bytes} from "./lib"
import "./ability.css"
async function content(file:File){
  if(file.size>16*1024*1024+65536)throw Error('压缩包过大，请控制在 16 MiB 以内')
  if(file.name.toLowerCase().endsWith('.md'))return file.text()
  const arr=new Uint8Array(await file.arrayBuffer())
  let data=''
  for(let i=0;i<arr.length;i+=16384)data+=String.fromCharCode(...arr.subarray(i,i+16384))
  return btoa(data)
}
function Share({skill,close,done}:{skill:boolean,close:()=>void,done:(r:Obj)=>void}){
  const [file,F]=useState<File>(),[ok,A]=useState(false),[drag,D]=useState(false)
  const a=useAction()
  return <Sheet title={skill?'上传 Skill':'发布 MCP 服务'} subtitle="共享给EDone团队" modal onClose={close}>
    <form className="stack" onSubmit={e=>{
      e.preventDefault()
      const args=formVals(e.currentTarget)
      a.run(async()=>skill?call("skill.upload",{filename:file!.name,content:await content(file!),confirm_team:ok}):call("connector.publish",{...args,confirm_team:ok}),done)
    }}>
      {skill?<><label className={cls("drop-zone",drag&&"hover")} onDragOver={e=>{e.preventDefault();D(true)}} onDragLeave={()=>D(false)} onDrop={e=>{e.preventDefault();D(false);F(e.dataTransfer.files[0])}}>
        <input type="file" accept=".skill,.md,.zip" onChange={e=>F(e.target.files?.[0])}/>
        {file?<><FileText size={26}/><strong>{file.name}</strong><small>{bytes(file.size)} · 点击重新选择</small></>:<><Upload size={26}/><strong>选择文件或拖放到这里</strong><small>SKILL.md、.skill 或 .zip</small></>}
      </label>
      <p className="note">每次提交一份技能。文件总量不超过 16 MiB、最多 512 个文件。SKILL.md 需要合法的 name 和 description。平台不会自动运行包内脚本。</p>
      <details className="disclosure"><summary>查看 SKILL.md 最小示例</summary>
        <Mono copy value={'---\nname: meeting-checklist\ndescription: 复核会议纪要中的行动项与责任人\n---\n\n按主题、行动项、责任人和期限逐条核对，标出未确认信息。'}/></details></>:
      <><Field label="服务名称"><input name="title" required maxLength={140}/></Field>
      <Field label="MCP 地址" hint="使用 HTTPS，不附加个人令牌、签名或查询参数。"><input required type="url" name="endpoint" maxLength={600} placeholder="https://…/mcp"/></Field>
      <Field label="用途与适用范围"><textarea required name="description" maxLength={4000}/></Field>
      <Field label="接入说明（选填）"><textarea name="instructions" maxLength={4000} placeholder="说明认证方式和所需权限，不要填写凭证。"/></Field></>}
      <label className="check"><input type="checkbox" checked={ok} onChange={e=>A(e.target.checked)}/>已确认不含敏感信息，同意向团队公开此{skill?'能力包':'入口及说明'}。</label>
      <div className="actions"><Btn onClick={close}>取消</Btn><Btn type="submit" disabled={!ok||skill&&!file} tone="primary" loading={a.busy}>确认发布</Btn></div>
    </form>
  </Sheet>
}
function SkillDetail({id,close,removed}:{id:string,close:()=>void,removed:()=>void}){
  const {me}=useApp()
  const s=useTool('skill.manifest',{id}),manifest=s.data?.manifest,r=s.data?.skill
  const [uri,U]=useState(''),[tab,T]=useState('content'),[remove,R]=useState(false),a=useAction()
  const current=uri||manifest?.uri
  const doc=useTool('skill.read',{uri:current},!!current&&can(me,'skill.read')&&tab==='content')
  const file=manifest?.resources.find((v:Obj)=>v.uri===current)
  const nameOf=(s:string)=>decodeURIComponent(s.slice(manifest.uri.lastIndexOf('/')+1))
  return <Sheet title={r?.title||"能力详情"} subtitle="Skill · 只读预览" onClose={close} wide>
    <Feedback state={s}/>
    {r&&<div className="stack">
      <div className="spread wrap"><div className="row"><Status tone="blue">{r.author}</Status><small>{r.count} 个文件 · {bytes(r.size)}</small>{r.script&&<Status tone="amber">含脚本</Status>}</div>
        <div className="actions">
          {!s.loading&&!r.restricted&&<ComputeAssist feature="skill" label="分析适用性" source={{id}}
            text={[r.title,r.description,r.script?'含脚本':'未标记脚本'].join('\n')}/>}
          <CopyBtn text={publicPath('ability',{skill:id})} label="复制链接"/>
          {can(me,'skill.download')&&<a href={'/files/skills/'+id} download className="btn primary"><Download size={15}/>下载 ZIP</a>}
        </div>
      </div>
      <p className="soft-text">{r.description}</p>
      <Evidence r={r}/>
      {r.script&&<p className="warn">包中包含脚本。请先核对来源、依赖和所需权限。预览与下载不会执行脚本。</p>}
      {r.normalized&&<p className="note">能力库副本已规范化名称或 YAML 格式。知识库中仍保留原始文件。</p>}
      <Tabs active={tab} items={[["content","文件预览"],["manifest","MCP 清单"],["about","来源与校验"]]} choose={T}/>
      {tab==='content'&&<><select aria-label="查看能力文件" value={current} onChange={e=>U(e.target.value)}>{manifest.resources.map((v:Obj)=><option value={v.uri} key={v.uri}>{nameOf(v.uri)} · {bytes(v.size)}</option>)}</select>
        <div className="skill-uri"><code>{current}</code><CopyBtn text={current} label="复制 URI" className="sm"/></div>
        <Feedback state={doc}/>
        {!can(me,'skill.read')?<Empty title="缺少文件读取权限"/>:doc.data&&!doc.loading&&
         (doc.data.text!==undefined?(current.endsWith('.md')?<Markdown text={doc.data.text.slice(0,85000)}/>:<Mono value={doc.data.text.slice(0,85000)}/>):<Empty title="二进制资源" hint="可下载完整 ZIP 文件后在本地查看。" icon={File}/>)}
        {doc.data?.text?.length>85000&&<small>当前只展示前 85,000 个字符，请下载查看全文。</small>}</>}
      {tab==='manifest'&&<><div className="note">使用 skills/get 获取此清单，再按资源 URI 调用 resources/read。发现长度或摘要变化时，应重新拉取清单。</div><Mono value={manifest} copy/></>}
      {tab==='about'&&<>
        <h3>资源文件</h3>
        {r.sources.map((source:string,i:number)=><a key={source+i} href={linkTo('kb',{doc:source})} className="link"><BookOpen size={15}/>打开来源 {i+1}<ArrowRight size={15}/></a>)}
        {!r.sources.length&&<small>{r.author} · {r.created?textDate(r.created,true):'资料库导入'}</small>}
        <small>清单 SHA-256</small><Mono value={r.digest} copy/>
        <small>已选文件 SHA-256</small><Mono value={file.digest} copy/>
        {(r.mine||me.admin)&&can(me,"skill.withdraw")&&<Btn tone="danger" onClick={()=>R(true)}>从共享中心下架</Btn>}
      </>}
      {remove&&<Sheet title="确认下架这份能力？" modal onClose={()=>R(false)} footer={<><Btn onClick={()=>R(false)}>取消</Btn><Btn tone="danger" loading={a.busy} onClick={()=>a.run(()=>call("skill.withdraw",{id}),removed)}>确认下架</Btn></>}>团队将不再能通过此入口读取或下载，已下载的副本不会被删除。</Sheet>}
    </div>}
  </Sheet>
}
function ConnectorDetail({id,close,removed}:{id:string,close:()=>void,removed:()=>void}){
  const {me}=useApp()
  const state=useTool("connector.get",{id}),r=state.data
  const [confirm,C]=useState(false),a=useAction()
  return <Sheet title={r?.title||"MCP 服务"} subtitle="团队登记的外部服务" onClose={close}>
    <Feedback state={state}/>
    {r&&<div className="stack">
      <small>{r.author} 发布 · {textDate(r.updated,true)}</small><p>{r.description}</p>
      <Mono value={r.endpoint} copy/><h3>接入配置</h3><Mono value={r.config} copy/>
      <p className="warn">本条目由团队成员提交。请核实服务归属并单独授权。不要把EDone个人令牌发送给其他服务。</p>
      {r.instructions&&<Markdown text={r.instructions}/>}
      {(r.mine||me.admin)&&can(me,"connector.withdraw")&&(!confirm?<Btn onClick={()=>C(true)}>撤下入口</Btn>:<div className="actions"><Btn onClick={()=>C(false)}>取消</Btn><Btn tone="danger" onClick={()=>a.run(()=>call('connector.withdraw',{id}),removed)}>确认撤下</Btn></div>)}
    </div>}
  </Sheet>
}

export default function Ability(){
  const {me,toast}=useApp()
  const [tab,T]=useState(param("tab")==="mcp"||param('connector')?'mcp':'skill')
  const skill=tab==='skill'
  const [text,Q]=useState(param("q")),q=useDebounce(text)
  const [review,setReview]=useState(false)
  const canReview=me.admin&&["skill.list","skill.manifest","skill.review_list","skill.review"].every(n=>can(me,n))
  const [kind,K]=useState("all")
  const [offset,O]=useState(0),limit=18
  const [share,H]=useState(false),[selected,S]=useState(param("skill")||param("connector"))
  const name=skill?"skill.list":"connector.list"
  const state=useTool(name,{q,limit,offset,...skill?{kind}:{}},can(me,name))
  function choose(id:string){S(id);changeParams(skill?{skill:id}:{connector:id})}
  function removed(){toast('已从共享中心撤下');choose('');state.refresh()}
  return <div className="abilities">
    <div className="heading"><div><h1>能力共享中心</h1><p>查看使用说明和来源，按需下载 Skill 或连接 MCP 服务。</p></div>
      <div className="actions">
        {skill&&canReview&&<Btn icon={ShieldCheck} onClick={()=>setReview(true)}>用途复核</Btn>}
        {can(me,skill?'skill.upload':'connector.publish')&&<Btn icon={skill?Upload:Plus} tone="primary" onClick={()=>H(true)}>{skill?'上传 Skill':'发布 MCP'}</Btn>}
      </div></div>
    <Tabs active={tab} items={[["skill","Skill 库"],["mcp","MCP 服务"]]} choose={t=>{T(t);K("all");O(0);Q("");changeParams({tab:t})}}/>
    <div className="spread wrap ability-filter">
      <div className="row"><Status tone="blue">{state.data?.total??'…'} 项</Status>
        {skill&&<select value={kind} aria-label="能力来源或审核状态" onChange={e=>{K(e.target.value);O(0)}}>
          <option value="all">全部能力</option><option value="imported">资料库导入</option><option value="team">成员上传</option><option value="mine">我的发布</option>
          <option value="verified">团队精品</option><option value="pending">待核实</option>
        </select>}</div>
      <div className="limited-search"><SearchBox value={text} onChange={v=>{Q(v);O(0)}} placeholder="搜索名称、用途或发布人"/></div>
    </div>
    {!skill&&<a className="panel builtin" href={linkTo("mcp")}>
      <span className="skill-ico"><img src="/brand/mark.svg" alt=""/></span>
      <div className="grow"><div className="row"><strong>EDone Team Space MCP</strong><Status tone="green">内置服务</Status></div>
        <p>知识检索、会话交接、项目与课程运营。使用独立个人令牌，按工具授权。</p></div>
      <span className="link">管理接入<ArrowRight size={15}/></span>
    </a>}
    <Feedback state={state} empty={!state.data?.total}>
      <Empty title={skill?"未找到匹配的 Skill":"暂无成员发布的 MCP"} hint={skill?"调整搜索词或来源试试。":"发布服务地址和使用说明后，同事可以从这里获取配置。"}/>
    </Feedback>
    <div className="ability-grid">{state.data?.items.map((r:Obj)=>(
      <button className="panel skill-card" key={r.id} onClick={()=>choose(r.id)}>
        <div className="spread"><span className={cls('skill-ico',r.script&&'code')}>{!skill?<PlugZap size={21}/>:r.script?<Terminal size={19}/>:<Boxes size={20}/>}</span>
          <div className="row wrap">{r.verified&&<Status tone="green">团队精品</Status>}{r.restricted&&<Status tone="amber">受限</Status>}{r.script&&<Status tone="amber">含脚本</Status>}<ArrowUpRight size={16}/></div></div>
        <h3>{r.title}</h3>
        <p className="clamp">{r.description}</p>
        <div className="spread"><small className="truncate">{r.author}</small><small>{skill?r.count+' 个文件 · '+bytes(r.size):textDate(r.updated)}</small></div>
      </button>))}
    </div>
    <Pager offset={offset} limit={limit} total={state.data?.total||0} onPage={v=>{O(v);window.scrollTo(0,0)}}/>
    {review&&canReview&&<SkillReview close={()=>{setReview(false);O(0);state.refresh()}}/>}
    {share&&<Share skill={skill} close={()=>H(false)} done={r=>{H(false);choose(r.id);state.refresh();toast(r.existing?'该能力已存在，已打开原版本':'已发布到团队')}}/>}
    {selected&&(skill?<SkillDetail id={selected} close={()=>choose("")} removed={removed}/>:<ConnectorDetail id={selected} close={()=>choose("")} removed={removed}/>)}
  </div>
}
