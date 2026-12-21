import {useState} from 'react'
import {ArrowUpRight, FileText, Save, Undo2, Upload} from 'lucide-react'
import {Btn, bytes, call, can, Empty, errText, Feedback, Field, fmt, linkTo, Obj, Pager, SearchBox, Sheet, Status, textDate, useApp, useDebounce, useTool} from './lib'
import ComputeAssist from './ComputeAssist'
import {encodeOriginal,extractText} from './knowledgeText'

export function useMaterials(){
  const {me}=useApp()
  const list=can(me,'session.list')&&can(me,'session.get')
  return {list,upload:list&&can(me,'session.register')&&can(me,'material.upload')}
}

export function UploadMaterial({close,saved}:{close:()=>void,saved:()=>void}){
  const [file,pick]=useState<File>(),[title,name]=useState(''),[body,edit]=useState('')
  const [previous,undo]=useState<string>(),[hint,detail]=useState('')
  const [attach,keep]=useState(true),[checked,confirm]=useState(false)
  const [busy,wait]=useState(false),[error,fail]=useState('')
  const withFile=file&&attach
  async function read(f?:File){
    if(!f||busy)return
    if(!f.size||f.size>16*1024*1024){fail('请选择非空且不超过 16 MiB 的文件。');return}
    fail('');wait(true);confirm(false)
    try{
      const result=await extractText(f)
      pick(f);keep(true);detail(result.hint)
      if(!title)name(f.name.replace(/\.[^.]+$/,'').slice(0,140))
      if(!body)edit(result.text)
      else detail('已保留手写稿。选取的文件作为附件，未替换现有文字。')
    }catch(e){fail(errText(e))}
    finally{wait(false)}
  }
  async function save(){
    if(busy||!title.trim()||!body.trim()||(withFile&&!checked))return
    fail('');wait(true)
    try{
      const entry={title,body,agent:'EDone知识库',device:'Web'}
      if(file&&attach)await call('material.upload',{...entry,filename:file.name,data_base64:await encodeOriginal(file)})
      else await call('session.register',{...entry,kind:'material'})
      saved()
    }catch(e){fail(errText(e))}
    finally{wait(false)}
  }
  return <Sheet title="上传与清洗" subtitle="知识库 · 我的素材" wide noClose={busy} onClose={close}
    footer={<><Btn onClick={close} disabled={busy}>取消</Btn>
      <Btn tone="primary" icon={Save} onClick={save} loading={busy}
        disabled={!title.trim()||!body.trim()||!!withFile&&!checked}>保存到我的素材</Btn></>}>
    <div className="stack">
      <p className="soft-text">保存后可在这里和个人画布中找到同一张素材卡，默认仅本人可见。选文件、编辑和保存不消耗算力。</p>
      {!file?<Field label="选择原件或直接粘贴文字" hint="不超过 16 MiB。TXT、MD、CSV、DOCX、PPTX 可尝试本机提取，PDF、表格和图片可附原件并手填说明。">
        <input type="file" aria-label="选择知识库原件" disabled={busy} accept=".txt,.md,.csv,.docx,.pptx,.pdf,.xlsx,.png,.jpg,.jpeg"
          onChange={e=>{const f=e.currentTarget.files?.[0];e.currentTarget.value='';read(f)}}/>
      </Field>:<>
        <div className="spread wrap"><span className="literal">{file.name} · {bytes(file.size)}</span>
          <Btn className="sm" disabled={busy} onClick={()=>{pick(undefined);detail('');confirm(false)}}>移除原件，保留文字</Btn></div>
        <small>{hint}</small>
      </>}
      <Field label="素材标题"><input aria-label="素材标题" maxLength={140} disabled={busy} value={title} onChange={e=>name(e.target.value)}/></Field>
      <div className="spread wrap"><strong>可编辑正文</strong><div className="actions">
        {previous!==undefined&&<Btn icon={Undo2} className="sm" disabled={busy} onClick={()=>{edit(previous);undo(undefined)}}>恢复清洗前文字</Btn>}
        <ComputeAssist feature="clean" label="清洗文字" text={body} disabled={busy||!body.trim()}
          applyLabel="替换本页草稿" apply={body.length<=16000?value=>{undo(body);edit(value);confirm(false)}:undefined}/>
      </div></div>
      <textarea aria-label="素材正文" rows={10} maxLength={160000} disabled={busy} value={body} onChange={e=>edit(e.target.value)}
        placeholder="粘贴资料或填写原件说明。清洗前可以预览和删减发送内容。"/>
      <small>{fmt(body.length)} / 160,000 字。{body.length>16000?'长文请分段清洗，核对后手动合并。':'清洗只处理你确认的文字，不把附件发送给模型。'}</small>
      {file&&<label className="check"><input type="checkbox" checked={attach} disabled={busy} onChange={e=>{keep(e.target.checked);confirm(false)}}/>同时保存未改动的原件</label>}
      {withFile&&<label className="check"><input type="checkbox" checked={checked} disabled={busy} onChange={e=>confirm(e.target.checked)}/>我已核对原件和隐藏批注，确认不含密钥或未授权信息。</label>}
      {error&&<div role="alert" className="warn">{error}</div>}
    </div>
  </Sheet>
}

export default function KnowledgeMaterials({open}:{open:()=>void}){
  const {upload}=useMaterials()
  const [query,set]=useState(''),[offset,page]=useState(0)
  const [id,select]=useState('')
  const q=useDebounce(query)
  const list=useTool('session.list',{scope:'mine',kind:'material',q,limit:20,offset})
  const record=useTool('session.get',{id,limit:160000},!!id)
  const r=record.data
  return <>
    <div className="library-search panel">
      <SearchBox value={query} onChange={value=>{set(value);page(0)}} placeholder="查找我的素材标题和摘要"/>
      <small>与个人画布共用素材。只有主动发布的版本对团队可见。</small>
    </div>
    <div className="panel documents">
      <Feedback state={list} empty={!list.data?.items.length}>
        <Empty icon={FileText} title={q?'未找到匹配的素材':'还没有个人素材'}
          action={upload&&<Btn icon={Upload} onClick={open}>添加第一份资料</Btn>}/>
      </Feedback>
      {list.data?.items.map((m:Obj)=><button key={m.id} className="doc-row result" onClick={()=>select(m.id)}>
        <div className="doc-open"><FileText size={18}/><div className="grow"><strong>{m.title}</strong>
          <small>{textDate(m.updated)} · 第 {m.version} 版 · {m.preview?.slice(0,100)}</small></div></div>
        <div className="doc-cat"><Status>{m.published?'有公开版':'仅本人'}</Status></div>
      </button>)}
    </div>
    <Pager offset={offset} total={list.data?.total||0} limit={20} onPage={page}/>
    {id&&<Sheet title={r?.id===id?r.title:'我的素材'} onClose={()=>select('')} wide>
      <Feedback state={record}/>
      {!record.loading&&r?.id===id&&<div className="stack">
        <div className="actions"><ComputeAssist feature="context" label="识别上下文" source={{id,version:r.version}} text={r.body}/>
          {r.material?.url&&<a className="btn" href={r.material.url} download>下载原件</a>}
          <a className="btn" href={linkTo('context',{session:id})}>在个人画布打开 <ArrowUpRight size={15}/></a>
        </div>
        <pre className="literal">{r.body}</pre>
      </div>}
    </Sheet>}
  </>
}
