import {useState} from "react"
import {Archive,ArrowUpRight,FolderPlus,Layers3,Plus,RotateCcw,Save,Waypoints} from "lucide-react"
import {Btn,call,can,Empty,Feedback,Field,formVals,linkTo,Me,Obj,Pager,SearchBox,Sheet,textDate,useAction,useApp,useDebounce,useTool} from "./lib"

export const hasTopics=(me:Me)=>["session.list","topic.list","topic.get"].every(n=>can(me,n))
const href=(topic:string)=>linkTo("context",{topic})
export function EditTopic({item,close,saved}:{item?:Obj,close:()=>void,saved:(t:Obj)=>void}){
  const a=useAction()
  const [archive,A]=useState(false)
  return <Sheet title={archive?"归档这张主题画布？":item?"管理主题":"创建主题画布"} subtitle="团队共创 · 独立画布" modal onClose={close}>
    <form className="stack" onSubmit={e=>{
      e.preventDefault()
      const f=formVals(e.currentTarget)
      const v=item?{id:item.id,revision:item.revision,archived:archive,...(archive?{name:item.name,purpose:item.purpose}:f)}:f
      a.run(()=>call(item?"topic.update":"topic.create",v),r=>saved({...v,...r}))
    }}>
      {!archive?<><Field label="主题名称"><input autoFocus name="name" defaultValue={item?.name} maxLength={64} required placeholder="例如，供应链改善方案共创"/></Field>
        <Field label="共创目标" hint="题名与目标对团队可见，请勿填写敏感信息。"><textarea name="purpose" defaultValue={item?.purpose} maxLength={360} rows={3} placeholder="要共同解决什么问题？需要补齐哪些资料？"/></Field>
        <p className="note">成员可加入已披露的卡片、整理位置和标注关系。个人会话与 Agent 引用始终由本人管理。</p>
      </>:<p className="warn">「{item?.name}」将从团队列表收起，原始会话与已授权引用保留。可在已归档中恢复。</p>}
      <div className="actions end">{item&&!archive&&<Btn tone="quiet" icon={Archive} onClick={()=>A(true)}>归档主题</Btn>}
        <Btn onClick={()=>archive?A(false):close()}>取消</Btn>
        <Btn type="submit" icon={item?Save:FolderPlus} loading={a.busy} tone={archive?"danger":"primary"}>{archive?"确认归档":item?"保存修改":"创建画布"}</Btn>
      </div>
    </form>
  </Sheet>
}

export default function TopicList({card,current}:{card?:Obj,current?:string}){
  const {me,toast}=useApp()
  const [draft,D]=useState(false),[archived,A]=useState(false),[query,Q]=useState(""),[offset,O]=useState(0)
  const [added,S]=useState<Obj>()
  const list=useTool("topic.list",{q:useDebounce(query),offset,limit:18,archived})
  const a=useAction()
  function join(t:Obj){
    if(!card)return
    a.run(async()=>{
      try{return await call("topic.place",{id:t.id,revision:t.revision,session_id:card.id,version:card.version})}
      finally{list.refresh()}
    },()=>{toast("已加入「"+t.name+"」");S(t)})
  }
  return <div className="stack">
    {card&&<div className="note">加入「{card.title}」的团队公开版 v{card.version}。更新公开版本后，主题将显示新版。撤回后将移出主题。</div>}
    {added&&<a className="btn soft" href={href(added.id)}>已加入 · 打开「{added.name}」<ArrowUpRight size={16}/></a>}
    <div className="spread wrap"><div className="actions">
      {can(me,"topic.create")&&!archived&&<Btn tone="primary" icon={Plus} onClick={()=>D(true)}>新建主题</Btn>}
      {!card&&can(me,"topic.update")&&<Btn tone="quiet" icon={Archive} onClick={()=>{A(!archived);O(0);Q("")}}>{archived?"回到团队主题":"已归档"}</Btn>}
    </div><small>{archived?"我可恢复的主题":"团队主题"} · {list.data?.total||0}</small></div>
    <SearchBox value={query} onChange={s=>{Q(s);O(0)}} placeholder="按主题、共创目标、卡片标题或发起人查找"/>
    <Feedback state={list} empty={!list.data?.total}>
      <Empty icon={Waypoints} title={query?"没有匹配的主题":archived?"暂无归档":"按主题一起整理资料"} hint={query?"换成卡片标题或发起人试试。":!archived?"每个项目或议题有自己的布局。将团队会话、文件、听记和方案放在同一张画布上。":""}/>
    </Feedback>
    {list.data?.items.map((t:Obj)=><section key={t.id} className="panel board-entry topic-entry">
      <div className="spread"><div className="row"><span className="card-kind mint"><Layers3 size={17}/></span><b>{t.name}</b></div>
        <small>{t.id===current?"当前主题":t.mine?"我发起的":t.author}</small></div>
      {t.purpose&&<p className="clamp">{t.purpose}</p>}
      <div className="spread wrap"><small>{t.cards} 张卡片 · {t.contributors} 位来源作者 · {textDate(t.updated)}</small>
        <div className="actions">
        {archived?<Btn icon={RotateCcw} loading={a.busy} onClick={()=>a.run(()=>call("topic.update",{id:t.id,revision:t.revision,name:t.name,purpose:t.purpose,archived:false}),()=>{toast("主题已恢复");list.refresh()})}>恢复主题</Btn>:
          <>{card&&<Btn className="sm" icon={Plus} tone="primary" disabled={added?.id===t.id} onClick={()=>join(t)} loading={a.busy}>{added?.id===t.id?"已加入":"加入此主题"}</Btn>}
          <a className="btn soft sm" href={href(t.id)}>打开画布<ArrowUpRight size={15}/></a></>}
        </div>
      </div>
    </section>)}
    <Pager total={list.data?.total||0} offset={offset} limit={18} onPage={O}/>
    {draft&&<EditTopic close={()=>D(false)} saved={t=>{D(false);if(card){join(t);list.refresh()}else location.assign(href(t.id))}}/>}
  </div>
}

export function AddToTopic({card}:{card:Obj}){
  const {me}=useApp()
  const [open,O]=useState(false)
  if(!card.published||card.published!==card.version||!hasTopics(me)||!can(me,"topic.place"))return null
  return <><Btn className="sm" icon={Layers3} onClick={()=>O(true)}>加入主题</Btn>
    {open&&<Sheet title="选择主题画布" subtitle="只添加已披露的团队版本" onClose={()=>O(false)} wide><TopicList card={card}/></Sheet>}</>
}
