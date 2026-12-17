import React,{useState} from "react"
import {ArrowUpRight,BookOpenCheck,Check,ChevronLeft,Clock3,Download,ExternalLink,Eye,FileLock2,Globe2,KeyRound,Link2,LockKeyhole,ShieldCheck,Unlink} from "lucide-react"
import {Btn,call,can,cls,CopyBtn,Empty,Feedback,Field,formVals,Obj,Pager,Sheet,Status,textDate,useApp,useAction,useTool} from "./lib"

const hues=[['blue','EDone蓝'],['ink','深墨'],['jade','松绿'],['iris','鸢尾']]
function ShowPage({page:p}:{page:Obj}){
  return <div className={'case-preview exhibit-'+p.palette}>
    <div className="ex-head"><span>EDone Team Space</span><small>CASE GALLERY</small></div>
    <div className="ex-cover"><small>{p.category}</small><h2>{p.title}</h2><p>{p.introduction}</p></div>
    <section><h3>01　业务问题</h3><p>{p.challenge}</p></section>
    <section><h3>02　如何实现</h3><ol>{p.steps.map((s:string,i:number)=><li key={i}>{s}</li>)}</ol></section>
    <section><h3>03　人的判断</h3><p>{p.review}</p></section>
    <section><h3>04　应用结果</h3><p>{p.outcome}</p></section>
    <section><h3>来源与适用范围</h3><p>{p.note}</p></section>
  </div>
}
function generate(){
  const bytes=new Uint8Array(12);crypto.getRandomValues(bytes)
  return btoa(String.fromCharCode(...bytes)).replaceAll('+','-').replaceAll('/','_')
}
export function ExhibitForm({row,close}:{row:Obj,close:()=>void}){
  const [page,P]=useState<Obj|null>(null),[sent,S]=useState<Obj|null>(null)
  const [free,F]=useState(false),[submitting,M]=useState(false)
  const [error,E]=useState('')
  function next(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault()
    const f=formVals(e.currentTarget),steps=f.steps.split('\n').map(v=>v.trim()).filter(Boolean)
    if(!steps.length||steps.length>10||steps.some(s=>s.length<2||s.length>250)){E('请填写 1 至 10 个步骤，每个步骤 2 至 250 字。');return}
    E('');P({...f,steps})
  }
  async function publish(e:React.FormEvent<HTMLFormElement>){
    e.preventDefault()
    if(submitting)return
    const f=formVals(e.currentTarget)
    E('');M(true)
    try{
      const code=free?null:generate()
      const r=await call('case.exhibit',{id:row.id,item_tag:row.item_tag,page,code,days:+f.days,reason:f.reason,
        authorized:!!f.authorized,redacted:!!f.redacted,public_link:free})
      S({...r,code})
    }catch(e){E(e instanceof Error?e.message:'发布未完成')}
    finally{M(false)}
  }
  function leave(){
    if(submitting)return
    if(!sent&&!window.confirm('尚未发布，关闭将放弃对外文稿。继续关闭？'))return
    close()
  }
  const alert=error&&<p className="warn" role="alert">{error}</p>
  return <Sheet key={sent?'done':page&&!page.editing?'review':'compose'} title={sent?'已生成独立展页':page&&!page.editing?'复核后对外展示':'撰写对外展稿'} subtitle="独立展页 · 网页端授权" onClose={leave} wide={!!page&&!page.editing&&!sent} modal noClose={submitting}>
    {sent?<div className="stack">
      <div className="row"><Status tone="green">已生效</Status><span>{textDate(sent.expires,true)} 到期</span></div>
      <Field label="展页地址"><input readOnly value={sent.url} onFocus={e=>e.target.select()}/></Field>
      <div className="actions"><CopyBtn label="复制对外链接" text={sent.url}/><a className="btn" target="_blank" rel="noreferrer" href={sent.url}>打开展页<ExternalLink size={15}/></a></div>
      {sent.code?<><Field label="访问码 · 仅显示本次" hint="建议通过另一渠道交给阅读者。丢失时可撤回链接后重新发布。">
        <input readOnly autoComplete="off" value={sent.code} onFocus={e=>e.target.select()}/></Field>
        <div className="actions"><CopyBtn label="复制访问码" text={sent.code}/></div></>:<p className="warn">任何持链接的人都能查看此展页。</p>}
      <Btn tone="primary" onClick={close}>完成</Btn></div>:page&&!page.editing?
      <form className="stack" onSubmit={publish}>
        <p className="note">请核对访客将看到的全部文字。内部正文、原件、审批记录和登录信息不会出现在展页中。</p>
        <ShowPage page={page}/>
        <div className="warn"><b>原件引用范围</b><br/>{row.boundary}</div>
        <Field label="授权依据（仅内部记录）" hint="填写批准范围、时间或审批记录编号，勿粘贴凭据和个人联系方式。"><input name="reason" required minLength={4} maxLength={300} placeholder="请按实际授权填写"/></Field>
        <div className="ex-form-row"><Field label="有效期"><select name="days" defaultValue="7">{[1,7,30,90,365].map(d=><option key={d} value={d}>{d} 天</option>)}</select></Field>
          <Field label="访问方式"><select aria-label="访问方式" value={free?"open":"code"} onChange={e=>F(e.target.value==="open")}>
            <option value="code">链接和独立访问码</option><option value="open">任何持链接的人</option>
          </select></Field></div>
        {free&&<label className="ex-check warn"><input type="checkbox" required/>我确认文稿允许任何持链接的人免登录查看。</label>}
        <label className="ex-check"><input name="authorized" type="checkbox" required/>我已获得对外使用授权，并核对署名、来源及引用限制。</label>
        <label className="ex-check"><input name="redacted" type="checkbox" required/>已移除未经许可的企业名、个人信息、联系方式和业务数据。</label>
        {alert}
        <div className="spread wrap"><Btn icon={ChevronLeft} disabled={submitting} onClick={()=>{E('');P({...page,editing:true})}}>返回修改</Btn>
          <Btn tone="primary" type="submit" icon={Globe2} loading={submitting}>确认发布对外展页</Btn></div>
      </form>:null}
    {!sent&&(!page||page.editing)&&<form className="stack" onSubmit={next}>
      <p>请单独撰写对外文稿。来源文字仅供核对，不自动复制。</p>
      <details className="disclosure"><summary>内部参考 · {row.title}</summary><div className="stack"><p>{row.summary}</p><p className="warn">{row.boundary}</p></div></details>
      <Field label="展示标题"><input name="title" maxLength={140} required defaultValue={page?.title}/></Field>
      <div className="ex-form-row"><Field label="场景或行业"><input name="category" maxLength={100} required defaultValue={page?.category}/></Field>
        <Field label="主题色"><select name="palette" defaultValue={page?.palette}>{hues.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></Field></div>
      {([["introduction","一句话说明",350],["challenge","业务问题",1600],["steps","如何实现 · 一个步骤一行",2510],["review","人的判断",1600],["outcome","应用结果与证据",1600],["note","来源与适用范围",600]] as const).map(([key,label,max])=>
        <Field label={label} key={key}><textarea rows={key==='steps'?5:3} name={key} minLength={2} maxLength={max} required
          defaultValue={key==="steps"?page?.steps?.join('\n'):page?.[key]} placeholder={key==='outcome'?'保留核验口径。尚无验证结果时，请明确标注。':undefined}/></Field>)}
      {alert}
      <Btn tone="primary" type="submit" icon={Eye}>预览访客页面</Btn>
    </form>}
  </Sheet>
}

export function AllExhibits({close,item}:{close:()=>void,item?:string}){
  const {me,toast}=useApp(),a=useAction(),[offset,O]=useState(0)
  const state=useTool("case.exhibits",{item,limit:12,offset})
  function revoke(id:string){
    if(window.confirm("撤回后，展页链接和访问码都会失效。确定撤回？"))
      a.run(()=>call("case.unshare",{id}),()=>{toast("对外展页已撤回");state.refresh()})
  }
  return <Sheet wide onClose={close} title="对外展页管理" subtitle={me.admin?"团队展页 · 管理员":"我发布的展页"}>
    <div className="stack">
      <p className="note">展页可独立打开。下载的 HTML 可以离线访问，不包含访问码保护，过期或撤回后已下载的副本仍可读取。</p>
      <Feedback state={state} empty={!state.data?.total}><Empty icon={Globe2} title="还没有对外展页" hint="请在团队案例中单独撰写脱敏稿，复核授权后再发布。"/></Feedback>
      {state.data?.items.map((x:Obj)=><section className="ex-listing stack" key={x.id}>
        <div className="spread wrap"><h3>{x.title}</h3><Status tone={x.active?"green":"gray"}>{x.revoked?"已撤回":x.active?"生效中":"已失效"}</Status></div>
        <div className="actions"><small>{x.protected?<LockKeyhole size={14}/>:<Globe2 size={14}/>} {x.protected?'访问码保护':'持链接可读'}</small>
          <small>{textDate(x.expires,true)} 到期</small><small>{fmtViews(x.views)}</small>
          {x.mine&&<small>我发布的</small>}</div>
        {x.active&&<div className="actions">
          <a className="btn" target="_blank" rel="noopener noreferrer" href={x.url}>打开展页 <ArrowUpRight size={16}/></a>
          <CopyBtn label="复制对外链接" text={x.url}/>
          <a className="btn" download href={'/files/exhibit/'+x.id} onClick={e=>{if(!confirm("离线 HTML 无访问控制，无法远程撤回。请确认授权范围允许保存副本。"))e.preventDefault()}}><Download size={16}/>下载 HTML</a>
        </div>}
        <div className="actions">
          <a className="link" href={'/case/'+x.item}>回到团队案例 <ArrowUpRight size={14}/></a>
          {!x.revoked&&can(me,'case.unshare')&&<Btn tone="quiet" icon={Unlink} loading={a.busy} onClick={()=>revoke(x.id)}>撤回展页</Btn>}
        </div>
      </section>)}
      <Pager offset={offset} limit={12} total={state.data?.total||0} onPage={O}/>
    </div>
  </Sheet>
}
const fmtViews=(n:number)=>n.toLocaleString('zh-CN')+' 次查看'
