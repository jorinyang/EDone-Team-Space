import ComputeAssist from "./ComputeAssist"
import {useMemo,useState} from "react"
import ConvertCase from "./ConvertCase"
import {Check,Mic,FileText,LoaderCircle,ArrowRight,Link2,Network,Upload,BookOpen,ChevronRight,HelpCircle,ClipboardList,X,Sparkles,History,CopyCheck,Unlink} from "lucide-react"
import {api,Btn,can,call,changeParams,cls,CopyBtn,Empty,External,Feedback,Field,formVals,linkTo,Markdown,Mono,Obj,param,SearchBox,Sheet,Status,Tabs,textDate,useApp,useAction,useDebounce,useTool,Pager,fmt} from "./lib"

const chars=(s:string)=>s.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g,".").length
async function readPart(id:string,version:number,part:string,length:number){
  if(!length)return ""
  const chunks:string[]=[]
  let offset=0
  while(offset<length){
    const r=await call("minutes.read",{id,part,offset,limit:150000})
    if(r.id!==id||r.version!==version||r.length!==length)throw new Error("听记已更新，请重新打开详情")
    chunks.push(r.body)
    if(r.next==null)break
    if(r.next<=offset)throw new Error("听记分页异常，请刷新后重试")
    offset=r.next
  }
  const content=chunks.join("")
  if(chars(content)!==length)throw new Error("未取回完整内容，请刷新后重试")
  return content
}
export function PublishMinutes({existing,close,published}:{existing?:Obj,close:()=>void,published:(r:Obj)=>void}){
  const [mode,M]=useState("mcp")
  const [notes,N]=useState("")
  const [transcript,T]=useState("")
  const nNotes=useMemo(()=>chars(notes),[notes]),nTranscript=useMemo(()=>chars(transcript),[transcript])
  const [ok,A]=useState(false)
  const [fields,F]=useState({source:existing?.source||"",title:existing?.name||"",occurred:existing?.occurred||""})
  function change(field:string,value:string){A(false);F(x=>({...x,[field]:value}))}
  const [omit,K]=useState(false)
  const omitted=existing&&existing.active!==false&&[existing.summary_size&&!notes.trim()?"纪要":"",existing.transcript_size&&!transcript.trim()?"转写":""].filter(Boolean).join("和")
  const {run,busy:working}=useAction()
  const [reading,L]=useState(false)
  const busy=working||reading
  const {toast,me}=useApp()
  async function restore(){
    if(!existing||busy||notes||transcript)return
    run(()=>Promise.all([readPart(existing.id,existing.version,"summary",existing.summary_size),readPart(existing.id,existing.version,"transcript",existing.transcript_size)]),
      ([s,t])=>{N(s);T(t);A(false);K(false);toast('已载入第 '+existing.version+' 版完整文字')})
  }
  async function load(f:File|undefined,set:(v:string)=>void){
    if(!f)return
    if(f.size>6500000){toast("请将听记拆分或精简至 180 万字以内","err");return}
    L(true);A(false)
    try{set(new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer()));A(false);K(false)}
    catch{toast("文件读取失败，请将文字另存为 UTF-8 再导入","err")}
    finally{L(false)}
  }
  async function loadDraft(f:File|undefined){
    if(!f||busy||notes||transcript)return
    if(f.size>13000000){toast('审阅稿过大，请精简后导入','err');return}
    A(false);K(false);L(true)
    try{
      const obj=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer()))
      const keys=['source','title','summary','transcript','occurred']
      if(!obj||Array.isArray(obj)||typeof obj!=='object'||Object.keys(obj).some(k=>!keys.includes(k)||typeof obj[k]!=='string'))throw Error()
      const match=/^(?:https:\/\/shanji\.dingtalk\.com\/app\/transcribes\/)?([A-Za-z0-9_-]{6,240})\/?$/.exec(obj.source||'')
      if(!match||!obj.title?.trim()||chars(obj.title)>140||(!obj.summary?.trim()&&!obj.transcript?.trim()))throw Error()
      const source='https://shanji.dingtalk.com/app/transcribes/'+match[1]
      if(existing&&existing.source!==source){toast('这份审阅稿与当前听记的来源不同','err');return}
      if(obj.occurred&&!/^\d{4}-\d{2}-\d{2}$/.test(obj.occurred))throw Error()
      F({source,title:obj.title,occurred:obj.occurred||''});N(obj.summary||'');T(obj.transcript||'')
      toast('审阅稿已载入本页，请核对全文后确认发布')
    }catch{toast('无法识别审阅稿，请导入EDone桥接生成的 UTF-8 JSON 文件','err')}
    finally{A(false);K(false);L(false)}
  }
  const example={agent:"你的智能体框架",device:"可分享的设备别名",source:existing?.source||"https://shanji.dingtalk.com/app/transcribes/听记ID",title:existing?.name||"会议主题",occurred:existing?.occurred||"YYYY-MM-DD",summary:"填写用户确认对团队公开的纪要",transcript:"可选，填写完整转写",confirm_team:true,...existing?{version:existing.version}:{}}
  return <Sheet title={existing?"发布新版听记":"发布钉钉听记"} subtitle="知识库与公共会话同步" onClose={close} wide>
    <div className="stack">
      <div className="dual"><span><Mic size={17}/>钉钉 AI 听记</span><ArrowRight size={15}/><span><BookOpen size={16}/>听记专区</span><span>＋</span><span><Network size={16}/>公共会话</span></div>
      <Tabs active={mode} items={[[ "mcp","通过 Agent 上传"],["form","粘贴或导入文本"]]} choose={x=>{A(false);M(x)}}/>
      {mode==="mcp"?<>
        <h3>让 Agent 先整理，再由你确认</h3>
        <p className="soft-text">在已连接EDone MCP 的 Agent 中粘贴以下要求。Agent 需有权限读取本人的钉钉听记。MCP 接收你选定的文字，不会自动读取钉钉中的全部会议。</p>
        <Mono copy value={'请读取这份钉钉听记 '+(existing?.source||'［粘贴我的听记链接］')+'。只整理我选择的纪要或逐字稿，检查分页和内容完整性，去掉临时下载地址、身份标识和密钥。用 edone.catalog 查听记，再用 edone.describe 加载 minutes.publish。填写本次实际使用的智能体框架 agent 和可分享设备别名 device。先让我预览并确认可对EDone团队公开。确认后通过 edone.write 按已加载定义执行 minutes.publish，同时发布到听记专区和公共会话看板。若使用完整列表，则直接调用同名业务工具。'+(existing?'更新第 '+existing.version+' 版，保留要继续公开的完整内容。':'')+'返回两个链接，并核对标题、版本和文本长度。'}/>
        <details className="disclosure"><summary>查看 MCP 参数示例</summary><Mono value={example}/></details>
        <details className="disclosure"><summary>通过本机桥接让 Agent 准备审阅稿</summary>
          <div className="stack tight">
            <p>安装并登录 dws。给EDone桥接的 stdio 启动参数加上 --minutes，使用有 minutes.publish 权限的令牌。此选项允许调用本机钉钉读取指定听记，只在信任的客户端启用。</p>
            <Mono copy value={'请用 edone.minutes.prepare 读取我指定的听记 '+(existing?.source||'［粘贴我的听记链接］')+'，parts 选 both。只把本机审阅稿的位置和字数发给我，不要回传正文。等我编辑完，调用 edone.minutes.inspect，征得我对该版向EDone团队公开的明确同意后，再填本次使用的 agent 框架和可分享设备别名 device，用同一 draft_id 和 sha256 调用 edone.minutes.publish。'+(existing?'传入 version '+existing.version+'。':'')+'核对返回的两处链接与校验结果。'}/>
            <p>也可以在「粘贴或导入文本」中选取审阅稿 JSON，核对后直接发布。</p>
          </div>
        </details>
        <details className="disclosure"><summary>从钉钉工作台 CLI 准备本机审阅稿</summary>
          <div className="stack tight"><p>本机安装 Python 3.10 或更高版本并登录 dws 后，解压桥接包，在解压目录执行。只要纪要时把 both 改为 summary，只有转写时改为 transcript。</p>
            <a className="link" href="/files/bridge/edone" download>下载EDone桥接与使用说明<ArrowRight size={14}/></a>
            <Mono value={'python edone_bridge.py minutes --url '+(existing?.source||'听记链接')+' --parts both'} copy/>
            <p>打开 review_file 核对并编辑文字。仅在同意对团队公开后，使用已配置令牌的环境执行下一步。</p>
            <Mono value={'python edone_bridge.py publish --agent 你的框架 --device 设备别名 --file "审阅稿路径.json" --confirm-team'+(existing?' --version '+existing.version:'')} copy/>
          </div>
        </details>
        <div><a className="link" href={linkTo("mcp",{tab:"tokens"})}>查看 MCP 接入指南<ArrowRight size={14}/></a></div>
      </>:<form className="stack" onSubmit={e=>{e.preventDefault()
          if(!ok||(omitted&&!omit)||busy||nNotes>250000||nTranscript>1800000)return
          const args={...fields,summary:notes,transcript,confirm_team:ok,...existing?{version:existing.version}:{}}
          run(()=>call("minutes.publish",args),published)
        }}>
        {existing&&<div className="warn">提交完整新版本以替换已发布的内容。旧版的画布引用会失效，更新后需要重新关联。</div>}
        {!notes&&!transcript&&<div className="stack tight">
          <label className="btn filelabel"><Upload size={16}/>导入EDone审阅稿 JSON<input aria-label="导入EDone审阅稿 JSON" disabled={busy} type="file" accept=".json,application/json" onChange={e=>{const f=e.target.files?.[0];e.target.value='';loadDraft(f)}}/></label>
          <small>选取本机桥接生成的文件，一次载入标题、纪要和转写。确认前只在本页处理。</small>
        </div>}
        {existing&&existing.active!==false&&can(me,"minutes.read")&&!notes&&!transcript&&<Btn onClick={restore} loading={busy}>载入当前版本的完整文字</Btn>}
        <Field label="听记链接或任务 ID"><input required name="source" value={fields.source} onChange={e=>change('source',e.target.value)} readOnly={!!existing} placeholder="https://shanji.dingtalk.com/app/transcribes/…"/></Field>
        <div className="cols-2"><Field label="会议主题"><input name="title" required maxLength={140} value={fields.title} onChange={e=>change('title',e.target.value)}/></Field>
        <Field label="会议日期（选填）"><input type="date" name="occurred" value={fields.occurred} onChange={e=>change('occurred',e.target.value)}/></Field></div>
        {[["会议纪要",notes,N,250000,nNotes],["逐字转写",transcript,T,1800000,nTranscript]].map(([title,val,set,max,count]:any)=><div className="stack tight" key={title}>
          <div className="spread"><strong>{title}</strong><label className="link filelabel"><Upload size={15}/>导入 TXT 或 MD<input disabled={busy} type="file" accept=".txt,.md" onChange={e=>load(e.target.files?.[0],set)}/></label></div>
          <textarea disabled={busy} aria-label={title} value={val} onChange={e=>{set(e.target.value);A(false);K(false)}} placeholder="纪要和转写至少填写一项，请移除不宜公开的内容。"/>
          {val&&<small className={count>max?'warn':''}>{fmt(count)} / {fmt(max)} 字</small>}
        </div>)}
        {can(me,"minutes.publish")&&<div className="actions">
          <ComputeAssist feature="minutes" label="提炼纪要" disabled={busy||!(transcript||notes).trim()}
            text={transcript.trim()||notes} applyLabel={notes?'追加到纪要':'填入纪要'}
            apply={value=>{N([notes,value].filter(Boolean).join('\n\n'));A(false);K(false)}}/>
          <small>先检查要发送的转写，生成结果只加入草稿。</small>
        </div>}
        {omitted&&<label className="check warn"><input type="checkbox" checked={omit} onChange={e=>{K(e.target.checked);A(false)}}/>已确认新版不再公开原有的{omitted}。</label>}
        <label className="check"><input type="checkbox" checked={ok} onChange={e=>A(e.target.checked)}/>我已核对分享范围和敏感信息，同意向整个EDone团队公开以上文字，允许其他会话引用。</label>
        <Btn type="submit" tone="primary" loading={busy} disabled={!ok||!!(omitted&&!omit)||nNotes>250000||nTranscript>1800000||(!notes.trim()&&!transcript.trim())}>确认并发布到两处</Btn>
      </form>}
    </div>
  </Sheet>
}

export function MinutesPanel({open}:{open:(id:string)=>void}){
  const {me,toast}=useApp()
  const [tab,choose]=useState("team")
  const [text,Q]=useState(""),q=useDebounce(text)
  const [offset,O]=useState(0)
  const [publish,P]=useState<Obj|null>(param("publish")?{}:null)
  const items=useTool("minutes.list",{q,mine:tab==="mine",offset,limit:22},can(me,"minutes.list"))
  const close=()=>{P(null);changeParams({publish:""})}
  return <section className="stack">
    <div className="minutes-hero">
      <div><div className="row"><Mic size={22}/><h2>钉钉 AI 听记</h2></div>
        <p>由成员选择纪要或转写，确认后同时发布到这里和公共会话看板。</p></div>
      {can(me,"minutes.publish")&&<Btn icon={Upload} tone="primary" onClick={()=>P({})}>发布听记</Btn>}
    </div>
    <div className="spread wrap">
      <Tabs compact active={tab} items={[["team","团队公开"],["mine","我的发布"]]} choose={x=>{choose(x);O(0)}}/>
      <div className="limited-search"><SearchBox value={text} onChange={x=>{Q(x);O(0)}} placeholder="搜索主题或发布人"/></div>
    </div>
    <div className="panel">
      <Feedback state={items} empty={!items.data?.total}><Empty icon={Mic} title="暂无已公开的听记" hint="听记默认保留在钉钉中，只有你确认发布的文字会出现在这里。" action={can(me,"minutes.publish")&&<Btn icon={Upload} onClick={()=>P({})}>上传第一份听记</Btn>}/></Feedback>
      {items.data?.items.map((r:Obj)=><div key={r.id} className="doc-row">
        <button className="doc-open" disabled={!r.active} onClick={()=>open(r.id)}>
          <span className="doc-type minutes"><Mic size={20}/></span><div className="grow">
            <strong>{r.name}</strong><small>{r.author}　·　{r.occurred||textDate(r.updated)}　·　第 {r.version} 版</small></div>
        </button>
        {r.active?<><div className="row desktop">{!!r.summary_size&&<Status tone="green">纪要</Status>}{!!r.transcript_size&&<Status tone="blue">转写</Status>}</div><ChevronRight size={16}/></>:
        <><Status>已撤回</Status><Btn onClick={()=>P(r)}>重新发布</Btn></>}
      </div>)}
    </div>
    <Pager offset={offset} limit={22} total={items.data?.total||0} onPage={O}/>
    {publish&&<PublishMinutes existing={publish.id?publish:undefined} close={close} published={r=>{close();toast('已同步到听记专区与公共看板');items.refresh();open(r.id)}}/>}
  </section>
}
export function MinuteView({id,close}:{id:string,close:()=>void}){
  const {me,toast}=useApp(),a=useAction()
  const [part,T]=useState('all'),[offset,O]=useState(0)
  const [edit,E]=useState(false),[withdraw,W]=useState(false)
  const state=useTool("minutes.read",{id,part,offset,limit:20000}),r=state.data
  return <Sheet title={r?.name||'听记详情'} subtitle="团队公开 · 钉钉 AI 听记" wide onClose={close}>
    <Feedback state={state}/>
    {r&&<div className="stack">
      <div className="spread wrap"><small>{r.author} 发布　·　{r.occurred||textDate(r.updated)}　·　第 {r.version} 版</small><External href={r.source}>在钉钉中打开</External></div>
      <div className="actions"><a className="btn primary" href={linkTo('context',{session:id})}><Network size={16}/>在画布中查看</a>
        {!state.loading&&<ComputeAssist feature="actions" label="识别行动项" source={{id,version:r.version}} text={r.body}/>}
        <ConvertCase id={id}/>
        {r.mine&&can(me,'minutes.publish')&&<Btn onClick={()=>E(true)}>更新版本</Btn>}
        {(r.mine||me.admin)&&can(me,'minutes.withdraw')&&<Btn onClick={()=>W(true)} icon={Unlink}>撤回</Btn>}
      </div>
      <Tabs items={([['all','全文'],...r.summary_size?[['summary','纪要']]:[],...r.transcript_size?[['transcript','转写']]:[]] as [string,string][])} active={part} choose={k=>{T(k);O(0)}}/>
      {state.loading?<LoaderCircle className="spin"/>:<Markdown text={r.body}/>}
      <Pager offset={offset} limit={20000} total={r.length} onPage={p=>{O(p);document.querySelector("dialog .sheet-body")?.scrollTo(0,0)}}/>
      {edit&&<PublishMinutes existing={r} close={()=>E(false)} published={()=>{E(false);T('all');O(0);state.refresh();toast('两个入口已同步更新')}}/>}
      {withdraw&&<Sheet modal title="从两个入口撤回听记？" onClose={()=>W(false)} footer={<><Btn onClick={()=>W(false)}>取消</Btn><Btn tone="danger" loading={a.busy} onClick={()=>a.run(()=>call('minutes.withdraw',{id,version:r.version}),()=>{toast('已撤回并通知引用方');close()})}>确认撤回</Btn></>}>
        <p>听记专区和公共看板会同时下架此版本。Agent 下次同步将收到剥离通知。此前已经读取或复制的内容无法远程抹除。</p></Sheet>}
    </div>}
  </Sheet>
}
