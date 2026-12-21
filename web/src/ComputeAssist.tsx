import {useEffect, useMemo, useRef, useState} from 'react'
import {createPortal} from 'react-dom'
import {ArrowUpRight, Check, Cpu, RefreshCw, Sparkles} from 'lucide-react'
import {api, Btn, can, CopyBtn, errText, Field, fmt, IconBtn, idempotency, linkTo, Sheet, site, useApp, useDebounce, useLoad} from './lib'
import {PER_FEN, yuan} from './computeMoney.js'
import type {Policy, Usage} from './ComputeShared'
import './computeAssist.css'

type Feature = 'assist'|'clean'|'read'|'minutes'|'actions'|'organize'|'context'|'project'|'case'|'skill'|'standard'|'workflow'
type Source = {id:string, version?:number, scope?:'auto'|'team'}
type Options = {name:string, instruction:string, models:{id:string,title:string}[],policy:Policy,used:Usage}
type Estimate = {reserved_nano:number,max_output:number,period:string}
type Answer = {text:string,truncated:boolean,charge:{cost_nano:number,estimated:number}}
type Props = {feature:Feature, label:string, text:string|(()=>string), source?:Source, compact?:boolean,
  disabled?:boolean, apply?:(text:string)=>void, applyLabel?:string}
const maxChars=16000
const periods=[['day','今日'],['week','本周'],['month','本月']] as const

// One shared entry point. Nothing is sent on page load or when selecting a file.
export default function ComputeAssist(props:Props){
  const {me}=useApp()
  const [draft,open]=useState<string>()
  if(!can(me,'compute.use')||site==='courses')return null
  function show(){open(typeof props.text==='function'?props.text():props.text)}
  return <>
    {props.compact?<IconBtn icon={Cpu} title={props.label} onClick={show}/>:
      <Btn icon={Sparkles} tone="soft" className="sm" disabled={props.disabled} onClick={show}>{props.label}</Btn>}
    {draft!==undefined&&createPortal(<Review {...props} initial={draft} close={()=>open(undefined)}/>,document.body)}
  </>
}

function Review({feature,source,initial,label,apply,applyLabel,close}:Props & {initial:string,close:()=>void}){
  const path='/compute/features/'+feature
  const options=useLoad<Options>(()=>api(path))
  const chars=useMemo(()=>Array.from(initial),[initial])
  const [text,set]=useState(()=>chars.slice(0,maxChars).join(''))
  const [model,choose]=useState(''),[answer,reply]=useState<Answer>()
  const [busy,wait]=useState(false),[problem,fail]=useState('')
  const lock=useRef(false)
  const selected=model||options.data?.models[0]?.id||''
  const size=text.trim()?new TextEncoder().encode(JSON.stringify(text)).length-2:0
  const amount=useDebounce(size,420)
  const quote=useLoad<Estimate>(()=>api(path+'/quote',{model:selected,size:amount}),
    [selected,amount],!!selected&&!!size&&amount===size&&!answer&&!busy&&!problem)
  const ready=!!quote.data&&!quote.loading&&!options.loading&&size===amount&&size>0&&!problem&&!answer
  function refresh(){
    fail('')
    options.refresh()
    quote.refresh()
  }
  async function send(){
    if(lock.current||!ready)return
    lock.current=true;wait(true);fail('')
    try{
      const result=await api<Answer>(path,{model:selected,text,source,nonce:idempotency()})
      reply(result)
    }catch(e){
      fail(e instanceof TypeError?'连接中断，请先核对用量，再决定是否重新发送。':errText(e))
    }
    finally{lock.current=false;wait(false)}
  }
  const warn=problem||options.error||quote.error
  const notice=useRef<HTMLDivElement>(null)
  useEffect(()=>{if(warn)notice.current?.scrollIntoView({block:'nearest'})},[warn])
  const data=options.data
  return <Sheet title={data?.name||label} subtitle="算力中心 · 站内应用" modal noClose={busy} onClose={close}
    footer={<>
      <Btn onClick={close} disabled={busy}>关闭</Btn>
      {answer?<><CopyBtn text={answer.text} label="复制结果"/>
        {apply&&!answer.truncated&&<Btn tone="primary" icon={Check} onClick={()=>{apply(answer.text);close()}}>{applyLabel||'填入草稿'}</Btn>}</>:
        warn?<Btn onClick={refresh} icon={RefreshCw}>重新检查</Btn>:
        <Btn tone="primary" loading={busy} icon={Sparkles} disabled={!ready} onClick={send}>{busy?'生成中':'确认发送'}</Btn>}
    </>}>
    <div className="stack compute-assist">
      {warn&&!answer&&<div ref={notice} role="alert" className="warn">{warn}</div>}
      {answer?<>
        <div className="spread wrap"><strong>模型结果 · 请核对</strong><span>{answer.charge.estimated?'估算':'本次用量'} {yuan(answer.charge.cost_nano,9)}</span></div>
        {answer.truncated&&<p role="alert" className="warn">已达到输出上限，内容可能不完整。请核对后再使用。</p>}
        <pre className="literal" tabIndex={0}>{answer.text}</pre>
        <p className="soft-text">结果还未保存或发布。{apply&&!answer.truncated?'填入后仍可编辑，请核对原文。':'请复制需要保留的内容。'}</p>
        <details><summary>核对已发送的文字</summary><pre className="literal">{text}</pre></details>
      </>:data?<>
        <div className="assist-budget" aria-label="我的剩余额度">
          {periods.map(([p,period])=>{
            const limit=data.policy[(p+'_fen') as 'day_fen'|'week_fen'|'month_fen']*PER_FEN
            const used=data.used[(p+'_nano') as 'day_nano'|'week_nano'|'month_nano']
            return <div key={p}><small>{period}剩余</small><strong>{limit?yuan(Math.max(0,limit-used),6):'不限'}</strong></div>
          })}
        </div>
        <Field label="使用模型"><select value={selected} disabled={busy} onChange={e=>{choose(e.target.value);fail('')}}>
          {data.models.map(m=><option value={m.id} key={m.id}>{m.title} · {m.id}</option>)}
        </select></Field>
        <p className="soft-text">{data.instruction}</p>
        {chars.length>maxChars&&<div className="warn">材料有 {fmt(chars.length)} 字，已选取前 {fmt(maxChars)} 字。请改为本次需要处理的片段，剩余文字不会发送。</div>}
        <Field label="核对发送内容" hint={fmt(Array.from(text).length)+' / 16,000 字 · 可删减或替换'}>
          <textarea aria-label="核对发送内容" autoFocus={!initial} rows={6} value={text} disabled={busy}
            placeholder="写下你的任务，粘贴需要处理的文字" onChange={e=>{set(Array.from(e.target.value).slice(0,maxChars).join(''));fail('')}}/>
        </Field>
        <div className="assist-preview" role="status">
          {busy?'模型正在处理，请勿重复提交。':!size?'填写文字后会试算预留金额。':ready?
            <span>预计预留 <b>{yuan(quote.data!.reserved_nano,9)}</b> · {quote.data!.period} · 最多输出 {fmt(quote.data!.max_output)} Token</span>:
            warn?null:'正在检查额度…'}
          <small>仅发送核对过的文字与任务指令。请移除隐私、密钥和机密资料。按发送时段及实际用量结算，个人、站内和团队共记一笔。</small>
        </div>
      </>:options.loading?<p role="status">正在读取模型和个人额度…</p>:null}
      <a className="link" href={linkTo('compute')} target="_blank" rel="noopener">查看我的算力与用量 <ArrowUpRight size={14}/></a>
    </div>
  </Sheet>
}
