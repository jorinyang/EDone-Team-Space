import {useState} from 'react'
import {Calculator, ExternalLink} from 'lucide-react'
import {Btn,Field,fmt,Sheet} from './lib'
import {Book,RateKey,RateValues,estimate,yuan,parseFen,PER_FEN} from './computeMoney.js'

const names:Record<RateKey,string>={input:'普通输入',read:'缓存命中',output:'输出',write:'缓存写入',long_write:'长时写入'}
const fields=Object.keys(names) as RateKey[]
export function RateCard({book}:{book:Book}){
  const writes=book.rates.some(r=>r.input!==r.write||r.write!==r.long_write)
  return <div className="cc-price stack tight">
    <div className="spread wrap"><strong>单价 · 元 / 百万 Token</strong>
      {book.source&&<a className="link" target="_blank" rel="noopener noreferrer" href={book.source}>厂商价格 <ExternalLink size={13}/></a>}</div>
    <div className="cc-prices">
      <div><span>计价档</span>{book.rates.map(r=><b key={r.label}>{r.label}</b>)}</div>
      {fields.slice(0,writes?5:3).map(k=><div key={k}><span>{names[k]}</span>
        {book.rates.map(r=><span key={r.label}>{r[k]}</span>)}</div>)}
    </div>
    {book.note&&<small>{book.note}</small>}
    {book.as_of&&<small>核价日期 {book.as_of}{book.usd&&' · 固定折算 1 美元 = '+book.usd+' 元'}</small>}
  </div>
}

export function PriceFields({preset,custom,manual,change,enabled}:{
  preset:Book|undefined,custom?:RateValues|null,manual:boolean,change:(v:boolean)=>void,enabled:boolean
}){
  return <div className="stack tight">
    <Field label="人民币计价方式">
      <select name="pricing" value={manual?'manual':'preset'} onChange={e=>change(e.target.value==='manual')}>
        <option value="preset">{preset?'使用内置厂商价目':'未匹配到内置价格'}</option>
        <option value="manual">自定义固定单价</option>
      </select>
    </Field>
    {manual?<><small>按人民币元 / 百万 Token 填写，最多 6 位小数。不区分缓存时请填普通输入价。固定单价会替代峰谷和长度分档。</small>
      <div className="cc-fields">{fields.map(k=><Field key={k} label={names[k]+'（元）'}>
        <input name={'price_'+k} required type="text" inputMode="decimal" pattern="(?:0|[1-9][0-9]{0,4})(?:[.][0-9]{1,6})?"
          title="请输入大于 0 的单价，最多 5 位整数、6 位小数" defaultValue={custom?.[k]||''}/></Field>)}</div></>:
      preset?<RateCard book={preset}/>:<small className={enabled?'cc-attention':''}>请核对厂商和模型 ID。若没有内置价格，选择「自定义固定单价」填写价格，或取消勾选「启用模型」后保存。</small>}
  </div>
}

export function customValues(form:FormData){
  return form.get('pricing')==='manual'?Object.fromEntries(fields.map(k=>[k,String(form.get('price_'+k)).trim()])):null
}

export type Choice={id:string,title:string,book:Book}
export function CalculatorButton({items,peak}:{items:Choice[],peak?:boolean}){
  const [open,show]=useState(false)
  const [choice,choose]=useState('')
  const [values,set]=useState({input:'10000',read:'0',output:'2000',write:'0',long_write:'0'})
  const [budget,change]=useState('1')
  if(!items.length)return null
  const {id,book}=items.find(i=>i.id===choice)||items[0]
  const writes=book.rates.some(r=>r.input!==r.write||r.write!==r.long_write)
  const amounts=Object.fromEntries(fields.map(k=>[k,(!writes&&(k==='write'||k==='long_write'))?0:
    values[k]===''?NaN:Number(values[k])])) as Record<RateKey,number>
  const quotes=book.clock?book.rates:[book.rates.find(r=>!r.upto||r.upto>=amounts.input)!]
  const titles:Record<RateKey,string>={...names,input:'总输入（含缓存）',read:'其中缓存命中',output:'输出（含思考）'}
  return <>
    <Btn className="sm" icon={Calculator} onClick={()=>show(true)}>价格换算</Btn>
    {open&&<Sheet title="价格换算" subtitle="人民币预算 · 仅试算，不发起模型调用" onClose={()=>show(false)}>
      <div className="stack cc-price-form">
        <Field label="参考模型" hint="价目用于比较成本。实际可用模型以团队授权为准。">
          <select value={id} onChange={e=>choose(e.target.value)}>{items.map(m=><option value={m.id} key={m.id}>{m.title}</option>)}</select>
        </Field>
        <div className="cc-fields">
          {fields.slice(0,writes?5:3).map(k=><Field key={k} label={titles[k]}>
            <input type="number" inputMode="numeric" min={0} step={1} max={10000000} value={values[k]}
              onChange={e=>set({...values,[k]:e.target.value})}/></Field>)}
          <Field label="预算（元）"><input type="number" inputMode="decimal" min={0} max={1000000} step="0.01" value={budget} onChange={e=>change(e.target.value)}/></Field>
        </div>
        <small>用量单位为 Token。总输入已包含缓存，命中与写入分别填写，不能重叠。</small>
        <div className="cc-quotes" aria-live="polite">{quotes.map(r=>{
          const nano=estimate(r,amounts)
          const fen=parseFen(budget)
          if(nano===null||fen===null)return <small key={r.label} className="cc-attention">预算精确到分。用量需填整数，缓存合计不得超过总输入。</small>
          return <div key={r.label}><small>{r.label}{book.clock&&peak!==undefined&&r.label===(peak?'高峰':'空闲')?' · 打开页面时':''}</small>
            <b>{yuan(nano,9)}</b>
            <small>{nano?'约可用 '+fmt(Math.floor(fen*PER_FEN/nano))+' 次':'请输入用量'}</small></div>
        })}</div>
        <RateCard book={book}/>
        <small>按相同用量连续调用估算，未考虑预留、次数及并发限制。企业承担上游费用，厂商账单以实际结算为准。</small>
      </div>
    </Sheet>}
  </>
}
