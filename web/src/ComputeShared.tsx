import {useState} from 'react'
import {Book,Rate,RateValues,PER_FEN,yuan} from './computeMoney.js'
import {Activity, ChartColumn, CircleAlert, KeyRound, ShieldCheck, Trash2} from 'lucide-react'
import {api, Btn, cls, fmt, Sheet, Status, textDate, useAction, useApp} from './lib'

export const apps = {center:'站内应用', client:'个人工具', courses:'课堂运行'}
export const scopes = {team:'全团队', ...apps}
export type App = keyof typeof apps
export type Scope = keyof typeof scopes
export const appIDs = Object.keys(apps) as App[]
export const limits = {
  day_fen:'今日额度', week_fen:'本周额度', month_fen:'本月额度',
  day_requests:'今日请求',rpm:'每分钟请求',parallel:'并发请求'
}
export type Limit = keyof typeof limits
type Counts=Record<'day_requests'|'rpm'|'parallel',number>
export type Usage=Counts & Record<'day_nano'|'week_nano'|'month_nano'|'day_unpriced'|'week_unpriced'|'month_unpriced',number>
export type Policy = Record<Limit,number> & {id:string, revision:number, enabled:boolean, models:string[], apps:App[]}
export type Entry = {id:string, title:string, provider:string, max_output:number, price:Book|null}
export type Model = Entry & {enabled:boolean, revision:number, channel:string, ready:boolean,custom_price:RateValues|null,
  direct?:{base_url:string|null}|null}
export type Credential = {id:string, uid:string, label:string, prefix:string, models:string[],
  name:string, expires:number, created:number, last_used:number|null, revoked:number|null}
type Call = {id:string, name:string, app:App, feature:string|null, room:string, label:string|null, model:string, started:number,
  units:number, estimated:number, elapsed_ms:number|null, code:number|null,
  input_tokens:number|null, output_tokens:number|null, state:'ok'|'failed'|'pending'|'interrupted',
  cost_nano:number|null,reserved_nano:number|null,cached_tokens:number|null,write_tokens:number|null,
  long_write_tokens:number|null,rate:Rate|null,usd:string|null,as_of:string|null,
  reserved_input:number|null,reserved_output:number|null}
type Totals = {tokens:number, requests:number,nano:number}
export type Report = {used:Usage, week:(Totals & {date:number})[], recent:Call[],
  features:{feature:string|null,app:App,nano:number,requests:number}[],
  models:(Totals & {model:string})[], apps:(Totals & {app:App})[],
  periods:(Totals & {period:string,input:number,cached:number,output:number,estimates:number})[]}
export type Personal = {policy:Policy, report:Report, keys:Credential[], models:Record<App,Entry[]>,peak:boolean,
  blocked:Partial<Record<App,string>>, providers:Record<string,string>, base_url:string, course_bridge:boolean}
export type Member = {id:string, name:string, role:string, active:number, granted:number, policy:Policy,
  used:Pick<Usage,'day_requests'|'month_nano'>}
export type Protection = {channel:string,windows:{id:string,label:string,used_nano:number,limit_nano:number,review:boolean}[]}
export type Team = {protection:Protection[],models:Model[], members:Member[], scopes:Policy[], keys:Credential[], channels:string[],
  report:Report, used:Record<Scope,Usage>, warning:string, course_bridge:boolean,prices:Record<string,Book>}
export type Dialog = {close:()=>void, refresh:()=>void}
export function toggle<T>(list:T[], item:T){
  return list.includes(item)?list.filter(x=>x!==item):[...list,item]
}
export function Note({children,warn=false}:{children:React.ReactNode,warn?:boolean}){
  const Icon=warn?CircleAlert:ShieldCheck
  return <div className={cls('cc-note',warn&&'caution')}><Icon size={17}/><div>{children}</div></div>
}
export function ModelChoices({items,chosen,set}:{items:Entry[],chosen:string[],set:(ids:string[])=>void}){
  return <div className="cc-choices">{items.map(m=>
    <label key={m.id}><input type="checkbox" checked={chosen.includes(m.id)} onChange={()=>set(toggle(chosen,m.id))}/>
      <span>{m.title}<small>{m.id}{'enabled' in m&&!m.enabled?' · 已停用':''}</small></span></label>)}
    {!items.length&&<small>还没有模型，请先在「模型与通道」中添加。</small>}
  </div>
}

function compact(n:number){
  return n<10000?fmt(n):n<1e8?Number((n/1e4).toFixed(1))+'万':Number((n/1e8).toFixed(1))+'亿'
}
export function Meters({usage,policy}:{usage:Usage,policy:Policy}){
  const meters=[
    ['今日已用',usage.day_nano,policy.day_fen*PER_FEN],
    ['本周已用',usage.week_nano,policy.week_fen*PER_FEN],
    ['本月已用',usage.month_nano,policy.month_fen*PER_FEN],
    ['今日请求',usage.day_requests,policy.day_requests]
  ] as const
  return <>
    <section aria-label="额度用量" className="panel cc-meters">
      {meters.map(([label,used,cap],idx)=>{
        const ratio=cap?Math.min(100,100*used/cap):0
        const value=(v:number)=>idx===3?fmt(v):yuan(v,6)
        const full=(v:number)=>idx===3?fmt(v):yuan(v,9)
        return <div key={label} className={cls('cc-meter',ratio>=90&&'near')}>
          <div className="spread"><span>{label}</span>{!!cap&&policy.enabled&&<small>{ratio>0&&ratio<1?'<1':Math.floor(ratio)}%</small>}</div>
          <b title={full(used)}>{value(used)}</b>
          <div className="cc-track"><i style={{width:ratio+'%'}}/></div>
          <small title={cap?'剩余 '+full(Math.max(0,cap-used)):undefined}>
            {!policy.enabled?'未开通':cap?'剩余 '+value(Math.max(0,cap-used))+' / '+value(cap):'本层未设上限'}</small>
        </div>
      })}
    </section>
    {!!(usage.month_unpriced||usage.week_unpriced)&&<Note warn>有未核价的历史调用，金额暂不含这些记录，请联系管理员核对。</Note>}
  </>
}

function task(row:{feature:string|null,app:App}){
  return row.feature||(row.app==='center'?'网页试用':apps[row.app])
}
const states={ok:['成功','green'],pending:['进行中','blue'],failed:['失败','red'],interrupted:['已中断','amber']}
export function Trends({report,team=false}:{report:Report,team?:boolean}){
  const [metric,metricSet]=useState<'nano'|'requests'>('nano')
  const [app,filter]=useState(''),[more,show]=useState(false)
  const max=Math.max(1,...report.week.map(w=>w[metric]))
  const recent=report.recent.filter(r=>!app||r.app===app)
  const [detail,inspect]=useState<Call>()
  const [breakdown,by]=useState<'model'|'app'|'feature'|'period'>('app')
  const items=breakdown==='app'?report.apps.map(x=>({...x,title:apps[x.app]})):
    breakdown==='feature'?report.features.map(x=>({...x,title:task(x)})):
    breakdown==='period'?report.periods.map(x=>({...x,title:x.period})):
    report.models.map(x=>({...x,title:x.model}))
  const scale=Math.max(1,...items.map(x=>x.nano))
  return <>
    <div className="cc-charts">
      <section className="panel">
        <header className="panel-head"><h2>近 7 天{metric==='nano'?'（元）':'请求'}</h2>
          <div className="cc-switch">{(['nano','requests'] as const).map(k=>
            <button key={k} aria-pressed={metric===k} onClick={()=>metricSet(k)}>{k==='nano'?'金额':'请求'}</button>)}</div>
        </header>
        <div className="cc-bars">{report.week.map((d,i)=>
          <div key={d.date} title={textDate(d.date)+' · '+yuan(d.nano,9)+' · '+fmt(d.tokens)+' Token · '+fmt(d.requests)+' 次请求'}>
            <b>{metric==='nano'?yuan(d.nano,2).replace('¥',''):compact(d.requests)}</b><i style={{height:Math.max(d[metric]?4:2,90*d[metric]/max)}}/>
            <small>{i===6?'今天':textDate(d.date).slice(5).replace('-','/')}</small>
          </div>)}</div>
      </section>
      <section className="panel">
        <header className="panel-head"><h2>本月用量</h2>
          <div className="cc-switch">{(['app','feature','model','period'] as const).map(k=>
            <button key={k} aria-pressed={breakdown===k} onClick={()=>by(k)}>{k==='app'?'入口':k==='feature'?'功能':k==='period'?'时段':'模型'}</button>)}</div>
        </header>
        <div className="cc-split">{items.sort((a,b)=>b.nano-a.nano).map(d=>
          <div key={d.title}><div className="spread"><span className="truncate" title={d.title}>{d.title}</span>
            <small title={yuan(d.nano,9)}>{yuan(d.nano,6)} · {fmt(d.requests)} 次</small></div>
            {'period' in d&&<small>输入 {fmt(d.input)}（命中 {fmt(d.cached)}） · 输出 {fmt(d.output)} Token{d.estimates?' · 另有 '+fmt(d.estimates)+' 笔预留或估算':''}</small>}
            <div className="cc-track"><i style={{width:(100*d.nano/scale)+'%'}}/></div></div>)}
          {!items.length&&<div className="cc-blank"><ChartColumn size={22}/>本月暂无用量</div>}
        </div>
      </section>
    </div>
    <section className="panel">
      <header className="panel-head"><h2>最近调用</h2>
        <select className="cc-small" aria-label="按工具筛选记录" value={app} onChange={e=>filter(e.target.value)}>
          <option value="">所有工具</option>{appIDs.map(k=><option key={k} value={k}>{apps[k]}</option>)}
        </select></header>
      <p>最近 50 条，按北京时间显示。点开可核对单价与实际用量。</p>
      {!recent.length?<div className="cc-blank"><Activity size={22}/>暂无调用记录</div>:
        recent.slice(0,more?50:6).map(r=><button key={r.id} className="cc-line cc-log" onClick={()=>inspect(r)}>
          <span className="cc-name"><strong>{r.model}</strong><small>{team?r.name+' · ':''}{task(r)}{r.room?' · '+r.room:''}{r.rate?' · '+r.rate.label:''}</small></span>
          <span className="cc-number" title={yuan(r.cost_nano,9)}>{r.state==='pending'?'预留 ':r.estimated?'估算 ':''}{yuan(r.cost_nano,6)}<small>{textDate(r.started,true)}</small></span>
          <Status tone={states[r.state][1]}>{states[r.state][0]}</Status>
        </button>)}
      {recent.length>6&&<button className="cc-more link" onClick={()=>show(!more)}>{more?'收起记录':'查看全部 '+recent.length+' 条'}</button>}
    </section>
    {detail&&<Sheet title="调用详情" subtitle={detail.model} modal onClose={()=>inspect(undefined)}>
      <dl className="cc-details">{[
        ['请求编号',detail.id],['发起人',detail.name],['工具',apps[detail.app]],['功能',detail.feature],['场次',detail.room],['个人密钥',detail.label],
        ['时间',textDate(detail.started,true)],['结果',states[detail.state][0]+(detail.code?' · '+detail.code:'')],
        ['耗时',detail.elapsed_ms!=null?fmt(detail.elapsed_ms)+' ms':'—'],
        ['人民币用量',yuan(detail.cost_nano,9)+(detail.state==='pending'?'（预留）':detail.estimated?'（估算）':'')],
        ['原预留金额',detail.reserved_nano==null?'':yuan(detail.reserved_nano,9)],
        ['计价档',detail.rate?.label],['价格版本',detail.as_of],['固定汇率',detail.usd?'1 美元 = '+detail.usd+' 元':''],
        ['单价单位',detail.rate?'元 / 百万 Token':''],
        ['普通输入',detail.rate&&detail.input_tokens!=null?fmt(detail.input_tokens-(detail.cached_tokens||0)-(detail.write_tokens||0)-(detail.long_write_tokens||0))+' × '+detail.rate.input:''],
        ['缓存命中',detail.rate&&detail.cached_tokens!=null?fmt(detail.cached_tokens)+' × '+detail.rate.read:''],
        ['缓存写入',detail.rate&&detail.write_tokens?fmt(detail.write_tokens)+' × '+detail.rate.write:''],
        ['长时写入',detail.rate&&detail.long_write_tokens?fmt(detail.long_write_tokens)+' × '+detail.rate.long_write:''],
        ['模型输出',detail.rate&&detail.output_tokens!=null?fmt(detail.output_tokens)+' × '+detail.rate.output:''],
        ['输入 Token',detail.input_tokens==null?'—':fmt(detail.input_tokens)],['输出 Token',detail.output_tokens==null?'—':fmt(detail.output_tokens)],
        [detail.estimated||detail.state==='pending'?'预留 Token':'合计 Token',fmt(detail.units)]
      ].map(([k,v])=>v?<div key={k}><dt>{k}</dt><dd>{v}</dd></div>:null)}</dl>
      <Note>{detail.state==='failed'?'请求未成功，已释放预留额度。':detail.estimated||detail.state==='pending'?'暂缺完整用量，金额为估算值。':'各项用量乘以对应单价，合计后除以一百万。缓存用量包含在输入中，思考用量包含在输出中。'} 员工无需付款。</Note>
    </Sheet>}
  </>
}

export function KeyList({items,refresh,team=false}:{items:Credential[],refresh:()=>void,team?:boolean}){
  const [target,ask]=useState<Credential>()
  const [all,show]=useState(false)
  const {toast}=useApp(),{busy,run}=useAction()
  const valid=(k:Credential)=>!k.revoked&&k.expires>Date.now()/1000
  const list=items.filter(k=>all||valid(k))
  return <section className="panel">
    <header className="panel-head"><h2>{team?'成员密钥':'我的密钥'}</h2>
      <label className="cc-check"><input type="checkbox" checked={all} onChange={()=>show(!all)}/>显示已失效</label>
    </header>
    {!list.length&&<div className="cc-blank"><KeyRound size={22}/>暂无{!all&&'有效'}密钥</div>}
    {list.map(k=><div className="cc-line" key={k.id}>
      <div className="cc-name"><strong>{team?k.name+' · ':''}{k.label}</strong>
        <small>{k.prefix}…　{fmt(k.models.length)} 个模型 · {textDate(k.expires)} 到期</small>
        <small>最近使用 {k.last_used?textDate(k.last_used,true):'从未使用'} · {k.models.join('、')}</small>
      </div>
      {valid(k)?<Btn icon={Trash2} tone="quiet" className="sm" onClick={()=>ask(k)}>撤销</Btn>:<Status>{k.revoked?'已撤销':'已到期'}</Status>}
    </div>)}
    {target&&<Sheet title="撤销个人密钥" onClose={()=>ask(undefined)} noClose={busy} modal
      footer={<><Btn disabled={busy} onClick={()=>ask(undefined)}>取消</Btn>
        <Btn tone="danger" loading={busy} onClick={()=>run(()=>api('/compute/revoke',{id:target.id}),()=>{
          ask(undefined);refresh();toast('已撤销密钥')
        })}>确认撤销</Btn></>}>
      <p>撤销后，{target.name} 的「{target.label}」将无法发起新请求。已配置这把密钥的工具需要更换密钥。</p>
    </Sheet>}
  </section>
}
