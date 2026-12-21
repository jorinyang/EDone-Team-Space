import ComputeAssist from "./ComputeAssist"
import React,{useEffect,useRef,useState} from "react"
import {ArrowLeft,ArrowUpRight,Archive,BookOpen,BookOpenCheck,Check,ChevronRight,Clock3,Expand,ExternalLink,FilePenLine,GalleryHorizontalEnd,Globe2,History,Layers3,Link2,LockKeyhole,Maximize2,PanelTop,Save,Send,ShieldCheck,Sparkles,Unlink,X,ZoomIn} from "lucide-react"
import {Btn,call,can,cls,CopyBtn,Empty,Feedback,Field,formVals,IconBtn,linkTo,Markdown,Obj,param,Sheet,Status,textDate,useApp,useAction,useTool} from "./lib"
import {Poster,caseNo} from "./Poster"
import {ExhibitForm,AllExhibits} from "./Exhibit"

type ViewProps={id:string,draft:boolean,close:()=>void,changed:()=>void,standalone?:boolean}
function SourceLink({row:r}:{row:Obj}){
  const {me}=useApp()
  const minute=r.source_type==='minute'
  return can(me,minute?'minutes.read':'kb.read')?<a className="btn" href={linkTo("kb",minute?{minute:r.source_id}:{doc:r.source_id,part:r.part||1})} target="_blank" rel="noreferrer"><BookOpen size={16}/>{minute?'查看原听记':r.origin==="catalog"?"查看原始合集":"核对原资料"}</a>:null
}
function Editor({row:r,cancel,saved}:{row:Obj,cancel:()=>void,saved:()=>void}){
  const a=useAction(),[seen,V]=useState(false)
  const form=useRef<HTMLFormElement>(null),dirty=useRef(false)
  const [draft,D]=useState(r)
  useEffect(()=>{
    const ask=(e:BeforeUnloadEvent)=>{if(dirty.current){e.preventDefault();e.returnValue=true}}
    window.addEventListener('beforeunload',ask)
    return()=>window.removeEventListener('beforeunload',ask)
  },[])
  function leave(){if(!a.busy&&(!dirty.current||window.confirm("尚有修改未保存，确定退出？")))cancel()}
  function save(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault()
    const content=formVals(e.currentTarget)
    a.run(()=>call("case.update",{id:r.id,version:r.latest,content}),()=>{dirty.current=false;saved()})
  }
  return <Sheet wide title={r.version===r.latest?'编辑案例草稿':'从第 '+r.version+' 版恢复'} subtitle={'仅本人可见 · 当前第 '+r.latest+' 版'} onClose={leave} noClose={a.busy}
    footer={<><Btn onClick={leave}>取消</Btn><Btn onClick={()=>{if(!seen){if(!form.current?.reportValidity())return;D({...r,...formVals(form.current)})}V(!seen)}}>{seen?'继续编辑':'检查排版'}</Btn>
      <Btn tone="primary" icon={Save} loading={a.busy} type="submit" form="case-editor">保存新版本</Btn></>}>
    <form ref={form} id="case-editor" onSubmit={save} onChange={()=>{dirty.current=true}}>
      <div className={cls('stack',seen&&'edit-hidden')}>
        <div className="spread wrap"><small>草稿保留原文位置。请核实引用范围和数据，删除多余内容后再发布。</small><SourceLink row={r}/></div>
        <Field label="案例标题"><input autoFocus required maxLength={140} name="title" defaultValue={r.title}/></Field>
        <div className="ex-form-row">{[['kind','案例类型'],['company','企业或情境'],['industry','行业'],['role','职位或职能']].map(([k,label])=><Field label={label} key={k}>
          <input maxLength={100} name={k} defaultValue={r[k]} required={k==='kind'}/></Field>)}</div>
        <Field label="实践阶段"><input name="stage" maxLength={100} defaultValue={r.stage}/></Field>
        <Field label="摘要"><textarea required name="summary" rows={3} maxLength={600} defaultValue={r.summary}/></Field>
        <Field label="引用范围"><textarea required name="boundary" rows={2} maxLength={600} defaultValue={r.boundary}/></Field>
        <Field label="案例正文 · Markdown" hint="可使用三级标题分为「业务问题」「任务链」「人的判断」「已有证据」「未验证与风险」。任务链下按行写编号步骤，海报会自动提取。">
          <textarea className="case-md-editor" required name="body" rows={20} maxLength={45000} defaultValue={r.body}/></Field>
      </div>
      {seen&&<div className="stack"><h2>{draft.title}</h2><p>{draft.summary}</p><div className="warn">{draft.boundary}</div><Markdown text={draft.body}/></div>}
    </form>
  </Sheet>
}

function Lightbox({r,close}:{r:Obj,close:()=>void}){
  const [zoom,Z]=useState(false)
  return <Sheet title={r.title} onClose={close} modal wide>
    <div className="poster-zoom"><button className={cls(zoom&&'zoomed')} aria-label={zoom?'还原海报':'放大海报'} onClick={()=>Z(!zoom)}><Poster row={r}/></button></div>
  </Sheet>
}

export default function CaseReader({id,draft,close,changed,standalone=false}:ViewProps){
  const {me,toast}=useApp(),a=useAction()
  const [mine,M]=useState(draft),[version,V]=useState<number|undefined>()
  const [show,H]=useState(param('edit')==='1'?'edit':''),[more,B]=useState(standalone)
  const [confirm,C]=useState('')
  const state=useTool('case.read',{id,draft:mine,version}),r=state.data
  const body=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    if(!standalone||!r?.title)return
    const t=document.title;document.title=r.title+' · EDone Team Space';return()=>{document.title=t}
  },[r?.title,standalone])
  function refresh(isDraft:boolean){
    V(undefined);M(isDraft);H('');C('');state.refresh();changed()
  }
  function changeView(d:boolean,v?:number){
    V(v);M(d);H('')
    if(standalone){
      const u=new URL(location.href);d?u.searchParams.set('draft','1'):u.searchParams.delete('draft');history.replaceState({},'',u)
    }
  }
  const team=r&&(r.origin==='catalog'||r.team_version===r.version)
  const published=r?.team_version
  const latest=r?.version===r?.latest
  const messages:Record<string,string[]>={
    publish:['发布到团队画廊？','团队成员将能搜索、阅读和摘录这个版本。换版会同时撤回此前对外展示的链接。'],
    withdraw:['撤回团队版本？','此案例与关联的对外展页会下架。个人草稿保留。此前已复制的内容无法远程删除。'],
    archive:['归档这个草稿？','归档后，这个案例将从个人草稿中移出，原资料不受影响。']
  }
  function decide(){
    const ver=confirm==="withdraw"?published:r.latest
    a.run(()=>call("case."+confirm,{id,version:ver,...(confirm==='publish'?{confirm_team:true}:{})}),()=>{
      toast(confirm==="publish"?"已发布到团队画廊":confirm==="withdraw"?"已撤回团队案例和外链":"已归档草稿")
      if(confirm==="archive"||!r.mine){changed();close();return}
      refresh(confirm!=="publish")
    })
  }
  const detail=r&&!state.loading&&<div className={cls('case-reader',standalone&&"solo")}>
    <div className="case-split">
      <div className="paper-stage">
        <button type="button" className="poster-target" aria-label="放大阅读完整海报" onClick={()=>H("zoom")}>
          <Poster row={r}/><span><Expand size={15}/>放大海报</span>
        </button>
      </div>
      <div className="case-side stack">
        <div className="spread wrap">
          <div className="row"><Status tone={team?'blue':'violet'}>{team?"团队案例":latest?"个人草稿":"历史草稿"}{r.version?' · 第 '+r.version+' 版':''}</Status>
          {r.featured&&<span className="curator"><Sparkles size={14}/>精选</span>}</div>
          <small>{caseNo(r)}</small>
        </div>
        <h2>{r.title}</h2><p className="lead">{r.summary}</p>
        <dl>{[['组织或情境',r.company],['行业',r.industry],['业务职能',r.role],['实践阶段',r.stage],['整理人',r.author]].filter(([,v])=>v).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        <div className="g-boundary"><ShieldCheck size={16}/><div><b>引用范围</b><p>{r.boundary}</p></div></div>
        <div className="g-primary">
          {!standalone&&<Btn tone="primary" icon={PanelTop} onClick={()=>{B(true);requestAnimationFrame(()=>body.current?.scrollIntoView({block:'start'}))}}>在此阅读案例<ChevronRight size={16}/></Btn>}
          {!standalone&&<a href={r.detail} target="_blank" rel="noopener noreferrer" className="btn"><ExternalLink size={16}/>独立打开<ArrowUpRight size={16}/></a>}
        </div>
        <div className="actions">
          {team&&can(me,'session.register')&&can(me,'canvas.graph')&&can(me,'canvas.place')&&<a className="btn" href={linkTo("context",{from_case:id})}><Layers3 size={16}/>摘录到画布</a>}
          {!state.loading&&(team||latest)&&<ComputeAssist feature="case" label="提炼案例"
            source={{id,version:r.origin==='catalog'?undefined:r.version,scope:team?'team':'auto'}}
            text={()=>[r.title,r.boundary,r.summary,r.body].filter(Boolean).join('\n\n')}/>}
          {team&&<CopyBtn label="复制内部链接" text={r.detail}/>}
          <SourceLink row={r}/>
        </div>
        {r.mine&&<div className="g-author stack">
          <div className="spread wrap"><b>版本与草稿</b><small>{published?'团队可见第 '+published+' 版':'尚未发布'}　·　最新第 {r.latest} 版</small></div>
          <div className="actions">
            <select aria-label="选择案例版本" value={r.version} onChange={e=>changeView(true,+e.target.value)}>
              {r.history.map((h:Obj)=><option value={h.version} key={h.version}>第 {h.version} 版　{ textDate(h.created,true) }</option>)}
            </select>
            {!latest&&<Btn onClick={()=>changeView(true)}>最新草稿</Btn>}
            {!team&&published&&<Btn onClick={()=>changeView(false)}>团队版本</Btn>}
          </div>
          <div className="actions">
            {can(me,"case.update")&&<Btn icon={FilePenLine} onClick={()=>H("edit")}>{latest?"编辑草稿":"以此版继续编辑"}</Btn>}
            {can(me,"case.publish")&&!team&&latest&&<Btn icon={Send} tone="primary" onClick={()=>C("publish")}>发布到团队</Btn>}
            {!published&&latest&&can(me,"case.archive")&&<Btn tone="quiet" icon={Archive} onClick={()=>C("archive")}>归档草稿</Btn>}
          </div>
        </div>}
        <div className="actions">
          {published&&(r.mine||me.admin)&&can(me,'case.withdraw')&&<Btn tone="quiet" icon={Unlink} onClick={()=>C("withdraw")}>撤回团队版</Btn>}
          {team&&r.item_tag&&<Btn tone="soft" icon={Globe2} onClick={()=>H("new")}>创建对外展页</Btn>}
          {team&&can(me,'case.exhibits')&&can(me,'case.exhibit')&&<Btn icon={Link2} tone="quiet" onClick={()=>H("exhibits")}>管理展页</Btn>}
        </div>
      </div>
    </div>
    {more&&<div className="case-body" ref={body}>
      <div className="spread wrap case-body-head"><h2>案例正文</h2><span>{r.kind}</span></div>
      {r.featured&&<div className="curator-box"><Sparkles size={17}/><span><b>入选理由</b>　{r.featured}</span></div>}
      <Markdown text={r.body}/>
      <div className="actions"><SourceLink row={r}/>{!standalone&&<Btn tone="quiet" onClick={()=>{B(false);body.current?.closest(".sheet-body")?.scrollTo(0,0)}}>收起正文</Btn>}</div>
    </div>}
    {show==="zoom"&&<Lightbox r={r} close={()=>H('')}/>}
    {show==="edit"&&r.mine&&can(me,'case.update')&&<Editor row={r} cancel={()=>H('')} saved={()=>{toast("新草稿已保存");refresh(true)}}/>}
    {show==="new"&&r.item_tag&&<ExhibitForm row={r} close={()=>H('')}/>}
    {show==="exhibits"&&<AllExhibits item={id} close={()=>H('')}/>}
    {confirm&&<Sheet title={messages[confirm][0]} modal onClose={()=>C('')} noClose={a.busy}
      footer={<><Btn disabled={a.busy} onClick={()=>C('')}>取消</Btn><Btn loading={a.busy} tone={confirm==="publish"?"primary":"danger"} onClick={decide}>{confirm==="publish"?"确认团队可见":confirm==='withdraw'?"确认撤回":"确认归档"}</Btn></>}>
      <div className="stack"><p>{messages[confirm][1]}</p><div className="warn">{r.boundary}</div></div>
    </Sheet>}
  </div>
  const contents=<><Feedback state={state}/>{state.loading&&r?<div className="loading">正在核对案例版本</div>:detail}</>
  if(standalone)return <section className="case-standalone"><div className="spread wrap"><a className="link" href="/?browse=1"><ArrowLeft size={16}/>返回案例画廊</a><span className="row"><LockKeyhole size={14}/>EDone团队内部</span></div>{contents}</section>
  return <Sheet title={r?.kind||"案例详情"} subtitle={r?.industry} wide modal onClose={close}>{contents}</Sheet>
}
