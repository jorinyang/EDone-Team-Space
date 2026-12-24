import ComputeAssist from "./ComputeAssist"
import KnowledgeMaterials,{UploadMaterial,useMaterials} from "./KnowledgeMaterials"
import {Contribute,exercises,origins,Sources} from "./Contribute"
import React,{useEffect,useState} from "react"
import {Upload,GalleryHorizontalEnd,FileText,Image,BookOpen,BookText,NotebookTabs,FileCode2,FileArchive,Presentation,Sheet as SheetI,ArrowRight,ArrowUpRight,CloudDownload,Search,ChevronRight,ChevronLeft,ExternalLink,Headphones,ShieldCheck,Sparkles,Check,Clock3,Film,Copy,LibraryBig,Layers3,Mic,RotateCcw,LockKeyhole,LoaderCircle,Info,FileSpreadsheet,ListFilter,Folder,Link2} from "lucide-react"
import {api,Btn,call,changeParams,cls,CopyBtn,Empty,External,Feedback,Field,formVals,linkTo,Markdown,Mono,Obj,param,publicPath,SearchBox,Sheet,Status,Tabs,textDate,useApp,useAction,useDebounce,useTool,Pager,fmt,site,can,bytes} from "./lib"
import {MinuteView,MinutesPanel} from "./Minutes"
import "./library.css"
import {EditSpec} from "./Loops"
import ConvertCase from "./ConvertCase"
const formats:Obj={
  pptx:['课件',Presentation,'orange'],bin:['课件',Presentation,'orange'],pdf:['PDF',FileText,'red'],
  doc:['Word',BookText,'blue'],docx:['Word',BookText,'blue'],html:['网页',FileCode2,'indigo'],
  xlsx:['表格',FileSpreadsheet,'teal'],md:['文档',NotebookTabs,'blue'],zip:['压缩包',FileArchive,"violet"],
  skill:['Skill',FileArchive,"violet"],hlink:['链接',Link2,'teal'],minutes:['听记',Mic,'teal']
}
const categories=[['','全部'],['案例','案例'],['课程','课程'],['方法论','方法论']] as const
function fileType(e:string):any[]{
  if(["jpg","jpeg","png","svg","ai","webp","tif"].includes(e))return ['图片',Image,'violet']
  if(["mov","mp4"].includes(e))return ['视频',Film,'orange']
  return formats[e]||[(e||"文档").toUpperCase(),FileText,"blue"]
}
function DocIcon({format}:{format:string}){
  const [n,I,tone]=fileType(format)
  return <span className={'doc-type '+tone} title={n}><I size={20}/></span>
}
function ConvertSpec({id,part,offset}:{id:string,part:number,offset:number}){
  const {me}=useApp(),a=useAction()
  const [draft,D]=useState<Obj>(),[saved,S]=useState<Obj>()
  const available=["kb.read","spec.list","spec.from_knowledge","spec.save"].every(n=>can(me,n))
  if(!available)return null
  function prepare(){
    a.run(async()=>{
      const [v,r,standards]=await Promise.all([call("spec.from_knowledge",{id,part,offset}),api("/registry?summary=1"),call("spec.list")])
      return {...v.draft,label:v.label,title:v.title,excerpts:v.excerpts,tools:r.items.filter((t:Obj)=>standards.tools.includes(t.name))}
    },D)
  }
  return <>
    <Btn icon={ShieldCheck} onClick={prepare} loading={a.busy}>一键转标准</Btn>
    {draft&&<EditSpec item={draft} tools={draft.tools} close={()=>D(undefined)} saved={r=>{D(undefined);S(r)}}/>}
    {saved&&<Sheet title="团队标准已保存" subtitle="原文出处已关联" onClose={()=>S(undefined)} modal>
      <div className="stack"><p>回到标准可以核对原文、创建流程，并设置触发条件与复核节点。</p>
      <div className="actions"><Btn onClick={()=>S(undefined)}>继续阅读</Btn><a className="btn primary" href={linkTo("mcp",{tab:"loops",spec:saved.id})}>查看标准与工作流<ArrowRight size={16}/></a></div></div>
    </Sheet>}
  </>
}
function DocumentView({id,from,at,close}:{id:string,from:number,at:number,close:()=>void}){
  const {me}=useApp()
  const [stack,S]=useState([{part:from,offset:at}])
  const cur=stack[stack.length-1]
  const [raw,R]=useState(false)
  const state=useTool("kb.read",{id,...cur,limit:16000},can(me,"kb.read")),r=state.data
  const [checking,K]=useState(false)
  const verdict=useTool('kb.check',{id,strict:false,min_chars:100},checking&&can(me,"kb.check"))
  function scroll(){document.querySelector('.sheet .sheet-body')?.scrollTo(0,0)}
  function next(v:{part:number,offset:number}){S(p=>[...p,v]);scroll()}
  const more=r?.next
  const reusable=r&&!r.restricted&&r.reusable!==false
  return <Sheet title={r?.name||'资料详情'} subtitle="知识库 · 原文与出处" wide onClose={close}>
    {can(me,"kb.read")?<Feedback state={state}/>:<p className="warn">你暂无阅读原文的权限。</p>}
    {r&&<div className="stack">
      <div className="doc-meta"><DocIcon format={r.format}/><div><strong>{r.path}</strong><small>{r.category}　·　{r.format.toUpperCase()}　·　{bytes(r.size)}　·　{r.quality}　·　{fmt(r.chars)} 字</small></div></div>
      <div className="actions">
        {can(me,"kb.download")&&r.format!=="hlink"&&(r.available?<a className="btn primary" href={"/files/kb/"+r.id} download><CloudDownload size={16}/>{r.original_format==="adoc"?"下载 Markdown":"下载原件"}</a>:<Status tone="amber">原件转存中</Status>)}
        {can(me,"kb.download")&&r.word&&<a className="btn" href={"/files/office/"+r.id} download><CloudDownload size={16}/>下载 Word</a>}
        {!state.loading&&reusable&&r.parts.length>0&&can(me,'session.register')&&can(me,'canvas.graph')&&can(me,'canvas.place')&&
          <a className="btn" href={linkTo("context",{from_doc:r.id,...cur})}><Layers3 size={16}/>摘录到画布</a>}
        {reusable&&r.format!=="hlink"&&!state.loading&&<ConvertCase id={r.id} part={cur.part}/>}
        {!state.loading&&reusable&&r.format!=="hlink"&&r.parts.length>0&&<ConvertSpec id={r.id} {...cur}/>}
        {reusable&&r.available&&["xlsx","csv","tsv","md","txt","ics"].includes(r.format)&&["project.plan","project.extract","kb.download"].every(n=>can(me,n))&&
          <a className="btn" href={linkTo("project",{schedule_doc:r.id})}>生成待确认排期</a>}
        {!r.details&&<External className="btn plain" href={r.source}>钉钉来源</External>}
        {!state.loading&&reusable&&r.parts.length>0&&<ComputeAssist feature="read" label="分析原文"
          source={{id:r.id}} text={()=>r.parts.map((p:Obj)=>[p.label,p.content].join('\n')).join('\n\n')}/>}
        {can(me,"kb.check")&&<Btn icon={ShieldCheck} onClick={()=>K(!checking)}>{checking?"收起检查":"资料检查"}</Btn>}
        <CopyBtn label="复制引用" text={'《'+r.name+'》 · '+(r.parts[0]?.label||r.quality)+' · '+publicPath('kb',{doc:id,...cur})}/>
      </div>
      {r.scope==='team'&&!reusable&&<div className="note">复用许可为「{r.details?.license}」。可按账号权限查阅，获得团队复用许可后才能生成案例、标准或排期。</div>}
      <Sources row={r} close={close}/>
      {checking&&<aside className="panel padded stack">
        <div className="spread wrap"><strong>知识复核 · 正文至少 100 字符</strong><CopyBtn label="复制资料编号" text={id}/></div>
        <Feedback state={verdict}/>
        {verdict.data&&<div className="actions">{Object.entries(verdict.data.checks).map(([label,ok])=><Status key={label} tone={ok?"green":"amber"}>{ok?"通过":"待核对"} · {label}</Status>)}</div>}
        <small>可将编号用于「标准与工作流」的知识复核模板。请另行核对内容准确性与授权范围。</small>
      </aside>}
      {r.thumbnail&&<a href={r.source} className={r.name.includes("反白")?"doc-img reversed":"doc-img"} target="_blank" rel="noreferrer"><img loading="lazy" decoding="async" alt={r.quality==='图像说明'?r.excerpt:r.name+' 预览'} src={r.thumbnail}/></a>}
      {r.quality==='图像说明'&&<p className="note">说明由资料整理时补充，供查找和识别素材。引用时请核对原图。</p>}
      {r.quality==='含识别文本'&&<p className="note">部分内容来自文字识别或音频转写。引用人名、数字和结论前，请核对原件。</p>}
      {r.restricted===1&&!r.details&&<div className="warn">此原件检测到疑似敏感信息。正文未向团队开放，请在受信任的环境复核。</div>}
      {r.parts.length>0?<><div className="spread wrap rule reading-toolbar"><div className="row">
        <span className="strong">{r.quality==='图像说明'?'图像说明':'提取正文'}</span><small>第 {r.parts[0]?.part} / {r.sections} 节</small>
      </div><div className="row">
        {r.sections>1&&<form className="jump-form" onSubmit={e=>{e.preventDefault();next({part:+formVals(e.currentTarget).part,offset:0})}}>
          <input aria-label="节序号" name="part" type="number" min={1} max={r.sections} required placeholder="节"/><button>跳转</button>
        </form>}
        {r.format==='md'&&<Btn className="sm" onClick={()=>R(!raw)}>{raw?'排版':'纯文本'}</Btn>}
      </div></div>
      {state.loading?<div className="loading"><LoaderCircle className="spin"/></div>:r.parts.map((p:Obj)=><section key={p.part} className="passage">
        <h4>{p.label}</h4>{r.format==="md"&&!raw?<Markdown text={p.content}/>:<pre className="literal">{p.content}</pre>}
      </section>)}
      <div className="spread"><Btn onClick={()=>{S([{part:1,offset:0}]);scroll()}}>回到开头</Btn>
        <div className="row"><Btn icon={ChevronLeft} disabled={stack.length<2} onClick={()=>{S(s=>s.slice(0,-1));scroll()}}>上一段</Btn>
        <Btn disabled={!more} onClick={()=>more&&next(more)}>继续阅读<ChevronRight size={15}/></Btn></div>
      </div></>:<Empty icon={r.format==='hlink'?Link2:FileText} title={r.format==='hlink'?'钉钉链接节点':'没有可展示的提取正文'} hint={r.format==='hlink'?'这里只保留了链接入口，请在钉钉中查看目标。':'可通过文件名查找，详细内容请打开原件。'}/>}
    </div>}
  </Sheet>
}
function Knowledge(){
  const {me,toast}=useApp()
  const material=useMaterials(),[upload,pick]=useState(false)
  const [tab,T]=useState(param('minute')||param('tab')==='minutes'?'minutes':material.list&&param('tab')==='mine'?'mine':'all')
  const [draft,D]=useState(param('q')),[q,Q]=useState(param('q'))
  const [mode,M]=useState("fast"),[category,C]=useState(""),[teacher,F]=useState(""),[format,G]=useState("")
  const [offset,O]=useState(0)
  const [selected,S]=useState<Obj|undefined>(param('doc')?{id:param('doc'),part:+param('part')||1,offset:+param('offset')||0}:undefined)
  const [minute,U]=useState(param("minute")),[tick,refresh]=useState(0)
  const stats=useTool("kb.stats",{},can(me,'kb.stats'))
  const [submit,setSubmit]=useState(param("submit")==="1"),[collection,K]=useState(["exercises","mine","duplicates"].includes(param("view"))?param("view"):"")
  const [filter,setFilter]=useState<Obj>({}),filterValues=useDebounce(filter)
  const full=!!q&&!collection
  const name=full?"kb.search":"kb.list",limit=24
  const results=useTool(name,full?{q,mode,category:category||null,limit:30}:{category:category||null,teacher,format,limit,offset,collection,q,...(collection==="exercises"?filterValues:{})},tab==='all'&&can(me,name))
  const allowSubmit=["kb.prepare","kb.submit","kb.read"].every(n=>can(me,n))
  const pickFilter=(k:string,value:string)=>{setFilter(f=>({...f,[k]:value}));O(0)}
  function chooseView(v:string){K(v);O(0);C("");F("");G("");Q("");D("");setFilter({});changeParams({view:v,q:""})}
  const data=results.data
  function search(){const v=draft.trim();O(0);changeParams({q:v});if(q===v)results.refresh();Q(v)}
  function open(r:Obj){
    if(r.category==='听记'){U(r.id);changeParams({minute:r.id});return}
    S(r);changeParams({doc:r.id,part:r.part,offset:r.offset})
  }
  const cats=stats.data?.categories||{}
  return <div className="library">
    <div className="heading"><div><h1>知识库</h1><p>{stats.data?fmt(stats.data.unique_documents??stats.data.documents)+' 份资料 · '+fmt(stats.data.documents)+' 条出处 · '+fmt(stats.data.minutes)+' 份团队听记':'浏览团队原件与来源记录'}</p></div>
      <div className="actions">
        {allowSubmit&&tab==="all"&&<Btn icon={Upload} tone="primary" onClick={()=>setSubmit(true)}>{collection==='exercises'?'提交考题与实训':'提交资料'}</Btn>}
        {material.upload&&<Btn icon={Upload} tone={tab==='mine'?'primary':'quiet'} onClick={()=>pick(true)}>上传与清洗</Btn>}
        <Tabs compact items={[["all","资料库"],["minutes","听记专区",cats['听记']],...material.list?[["mine","我的素材"] as [string,string]]:[]]}
          active={tab} choose={v=>{T(v);changeParams({tab:v})}}/></div></div>
    {upload&&<UploadMaterial close={()=>pick(false)} saved={()=>{
      pick(false);refresh(tick+1);T('mine');changeParams({tab:'mine'});toast('已保存到我的素材，仅本人可见')
    }}/>}
    {tab==="mine"?<KnowledgeMaterials key={tick} open={()=>pick(true)}/>:tab==="minutes"?<MinutesPanel key={tick} open={id=>{U(id);changeParams({minute:id})}}/>:<>
      <div className="library-search panel">
        <SearchBox value={draft} onChange={v=>{D(v);if(!v){Q('');O(0);if(category==='听记')C('');changeParams({q:''})}}} onEnter={search} placeholder={collection?"按标题、项目或出处查找":"搜索资料原文、标题或会议内容"} extra={<Btn tone="primary" onClick={search} loading={results.loading&&!!q}>检索</Btn>}/>
        {collection?<small>在当前范围内查找。切回全部资料可检索正文。</small>:<div className="spread wrap"><Tabs compact items={[["fast","快速检索"],["deep","深入检索"]]} active={mode} choose={M}/>
        <small className="row tight"><ShieldCheck size={14}/>SAG-Wiki · {mode==='fast'?'服务器全文索引':'服务器内重排 · 可能需要数秒'}</small></div>}
      </div>
      <div className="kb-filter"><Tabs compact items={[["","全部资料"],["exercises","考题与实训"],["mine","我的提交"],["duplicates","相同内容"]]} active={collection} choose={chooseView}/>
        {collection==="exercises"&&<><input aria-label="课程名称" placeholder="课程名称" value={filter.course||""} onChange={e=>pickFilter("course",e.target.value)}/>
          <input aria-label="适用对象" placeholder="适用对象" value={filter.audience||""} onChange={e=>pickFilter("audience",e.target.value)}/>
          <select aria-label="题型" value={filter.exercise||""} onChange={e=>pickFilter("exercise",e.target.value)}><option value="">所有题型</option>{exercises.map(v=><option key={v}>{v}</option>)}</select>
          <select aria-label="题目来源" value={filter.material||""} onChange={e=>pickFilter("material",e.target.value)}><option value="">全部出处</option>{origins.map(v=><option key={v}>{v}</option>)}</select></>}
        {collection==="exercises"&&<small>按提交人标注的课程、题型和适用对象筛选。</small>}
        {collection==="duplicates"&&<small>相同文件只展示一次。点击可查看各条出处，原件及权限保持不变。</small>}</div>
      <div className="lib-filters spread wrap">
        {collection!=="exercises"&&<Tabs active={category} items={[...categories.map(([k,v])=>[k,v,k?cats[k]:stats.data?.documents]),...(full?[['听记','听记',cats['听记']]]:[])] as [string,string,number?][]} choose={k=>{C(k);O(0)}}/>}
        {!full?<div className="actions">
          <select aria-label="资料来源" value={teacher} onChange={e=>{F(e.target.value);O(0)}}><option value="">全部来源</option>{stats.data?.teachers.map((r:Obj)=><option key={r.teacher} value={r.teacher}>{r.teacher} · {r.n}</option>)}</select>
          <select aria-label="文件格式" value={format} onChange={e=>{G(e.target.value);O(0)}}><option value="">文件格式</option>{stats.data?.formats.map((r:Obj)=><option key={r.format} value={r.format}>{r.format.toUpperCase()} · {r.n}</option>)}</select>
        </div>:<Btn tone="quiet" icon={RotateCcw} onClick={()=>{Q('');D('');C('');O(0);changeParams({q:''})}}>清除搜索</Btn>}
      </div>
      {full&&<div className="query-info">{results.loading?<span><LoaderCircle size={14} className="spin"/> 正在检索「{q}」</span>:
       <><span>「{q}」 · {data?.items.length||0} 条结果</span><small>{data?.engine}　{data?.elapsed_ms!=null?(data.elapsed_ms/1000).toFixed(2)+' 秒':''}</small></>}{data?.note&&<span className="warn">{data.note}</span>}</div>}
      <div className="panel documents">
        {!full&&<div className="doc-labels"><span>资料名称与来源</span><span>分类</span><span>大小</span><span>更新时间</span></div>}
        <Feedback state={results} empty={!data?.items?.length}><Empty icon={Search} title={can(me,name)?"没有匹配的资料":"尚无查看权限"} hint={collection==="exercises"?"提交课程资料时选择题型，注明是否实际使用、参考答案和评分依据。":"可以尝试不同的关键词或选择其他资料分类。"}/></Feedback>
        {!results.loading&&data?.items?.map((r:Obj)=><button key={r.id} className={cls("doc-row",full&&"result")} onClick={()=>open(r)}>
          <div className="doc-open"><DocIcon format={r.format}/><div className="grow">
            <strong>{r.name} {r.restricted===1&&<LockKeyhole size={13}/>} {r.source_count>1&&<Status tone="blue">{r.source_count} 条出处</Status>}</strong>
            {r.details&&<small>{[r.scope==="private"?"仅自己":r.teacher,r.details.exercise,r.details.audience,r.details.exercise?r.details.material:"",r.details.license].filter(Boolean).join(" · ")}</small>}
            <small className="truncate">{r.path}　·　{r.format.toUpperCase()}{r.quality&&'　·　'+r.quality}</small>
            {q&&r.excerpt&&<div className="excerpt">{r.excerpt}</div>}
            {q&&r.heading&&<small className="evidence-line">{r.heading}{r.start_line!=null&&r.end_line!=null&&'　·　行 '+r.start_line+'–'+r.end_line}</small>}
          </div></div>
          <div className="doc-cat"><Status tone={{课程:'green',案例:'blue',方法论:'violet',听记:'amber'}[r.category as '课程']}>{r.category}</Status></div>
          {!full&&<><span className="doc-bytes">{bytes(r.size)}</span><time>{textDate(r.updated)}</time></>}
        </button>)}
        {results.loading&&data&&<div className="loading"><LoaderCircle size={18} className="spin"/>查找中</div>}
      </div>
      {!full&&<Pager offset={offset} limit={limit} total={data?.total||0} onPage={n=>{O(n);window.scrollTo({top:0})}}/>}
    </>}
    {submit&&allowSubmit&&<Contribute exam={collection==="exercises"} close={()=>{setSubmit(false);changeParams({submit:""})}} done={id=>{setSubmit(false);T("all");changeParams({submit:"",tab:"all"});stats.refresh();results.refresh();open({id})}}/>}
    {selected&&<DocumentView key={selected.id} id={selected.id} from={selected.part||1} at={selected.offset||0} close={()=>{S(undefined);changeParams({doc:'',part:'',offset:''});stats.refresh();results.refresh()}}/>}
    {minute&&<MinuteView id={minute} close={()=>{U('');changeParams({minute:''});stats.refresh();refresh(tick+1);results.refresh()}}/>}
  </div>
}

export default Knowledge
