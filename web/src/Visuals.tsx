import {useId} from 'react'
import {ArrowRight,Send,ShieldCheck,ArrowUpRight} from "lucide-react"
import {domains,site} from "./lib"

export function Brand({light=false}:{light?:boolean}){
  return <span className={'brand'+(light?' brand-light':'')}><img src="/brand/mark.svg" alt=""/><span><b>EDone</b> Team Space</span></span>
}
export function Blueprint(){
  const nid=useId().replace(/[^a-zA-Z0-9]/g,"")
  const id=(s:string)=>nid+s
  const fill=(s:string)=>"url(#"+id(s)+")"
  const face='M-198 -11 L-23 -99 Q0 -111 23 -99 L198 -11 Q220 0 198 11 L23 99 Q0 111 -23 99 L-198 11 Q-220 0 -198 -11Z'
  const lower='M-209 0V14 Q-209 21 -198 26 L-23 114Q0 126 23 114L198 26Q209 21 209 14V0L0 99Z'
  const large='M-252 -12L-24 -126Q0 -138 24 -126L252 -12Q276 0 252 12L24 126Q0 138 -24 126L-252 12Q-276 0 -252 -12Z'
  return <svg viewBox="0 0 720 630" role="img" aria-label="EDone的会话、知识与工具通过同一套连接协作" className="blueprint">
    <defs>
      <linearGradient id={id('glass')} x1="0" y1="0" x2=".85" y2="1">
        <stop stopColor="#fff"/><stop offset=".45" stopColor="#f5faff" stopOpacity=".96"/><stop offset="1" stopColor="#bedbff" stopOpacity=".9"/>
      </linearGradient>
      <linearGradient id={id('edge')} x1="0" y1="0" x2="1" y2="0"><stop stopColor="#84acf0"/><stop offset=".08" stopColor="#cce2ff"/><stop offset=".45" stopColor="#a2c2f6"/><stop offset=".5" stopColor="#c3d9fa"/><stop offset=".55" stopColor="#79a2e9"/><stop offset="1" stopColor="#a5c2ef"/></linearGradient>
      <linearGradient id={id('satin')} x1=".12" y1="0" x2=".9" y2=".96"><stop stopColor="#7599f7"/><stop offset=".46" stopColor="#336bea"/><stop offset="1" stopColor="#032ea8"/></linearGradient>
      <linearGradient id={id('depth')}><stop stopColor="#3261cf"/><stop offset=".48" stopColor="#073aae"/><stop offset=".54" stopColor="#0130a1"/><stop offset="1" stopColor="#00227e"/></linearGradient>
      <linearGradient id={id('bar')} x1=".1" y1=".9" x2=".5" y2=".1"><stop stopColor="#2968df" stopOpacity=".09"/><stop offset=".9" stopColor="#91c5ff" stopOpacity=".44"/></linearGradient>
      <pattern id={id("paper")} patternUnits="userSpaceOnUse" width="84" height="42"><path fill="none" stroke="#82a3d7" strokeWidth=".8" opacity=".36" d="M0 0L84 42M84 0L0 42"/><circle cx="42" cy="21" r="2" fill="#648bd3" opacity=".44"/></pattern>
      <radialGradient id={id('fade')} r=".53"><stop stopColor="white"/><stop offset=".7" stopColor="white" stopOpacity=".82"/><stop offset="1" stopColor="white" stopOpacity="0"/></radialGradient>
      <mask id={id('halo')}><rect width="720" height="630" fill={fill('fade')}/></mask>
      <filter id={id('soft')} x="-80%" y="-80%" width="260%" height="300%"><feGaussianBlur stdDeviation="20"/></filter>
      <filter id={id('soft2')} x="-80%" y="-80%" width="260%" height="300%"><feGaussianBlur stdDeviation="7"/></filter>
    </defs>
    <rect width="720" height="630" fill={fill('paper')} mask={fill('halo')}/>
    <g transform="translate(358 423)" fill="none">
      <path d={large} stroke="#7a9fdf" strokeDasharray="5 6"/>
      <path d={face} fill="#265aad" opacity=".28" filter={fill('soft')} transform="translate(2 18)"/>
      <path d="M-166 55l-55 28h-62l-35 18m467-38 56 28h71l35 17m-315 2v24l-46 22" stroke="#688fd8" strokeWidth="1.5"/>
      {[[ -318,101],[311,108],[-50,156]].map(([x,y])=><g key={x}><circle cx={x} cy={y} r="5" fill="#4778d5"/><circle cx={x} cy={y} r="10" stroke="#7294d2" opacity=".56"/></g>)}
    </g>
    {[423,337,236].map((y,i)=><g key={i} transform={'translate(358 '+y+')'}>
      {i!==0&&<path d={face} transform="translate(0 43) scale(.88)" fill="#2251af" opacity={i===1?.34:.18} filter={fill('soft2')}/>}
      <path d={lower} fill={fill(i===0?'depth':'edge')} stroke={i===0?'#2758d3':'#93b9f1'} strokeWidth=".8"/>
      <path d={face} fill={fill(i===0?'satin':'glass')} stroke={i===0?'#81b6ff':'#fdfefe'} strokeWidth="2"/>
      <path d={face} transform="scale(.935)" fill="none" stroke={i===0?'#9dc4ff':'#82aeed'} opacity=".6"/>
      {i<2&&<g>
        <path d="M-144 -10l113-56q31-15 62 0l113 56q20 10 0 20l-113 56q-31 15-62 0L-144 10Q-164 0-144 -10" fill={i===0?'#74c2ff':'#5b8fe3'} opacity=".18"/>
        {[-136,-102,-68,68,102,136].map((x,j)=><g key={x}>
          <path d={'M'+x+' 0v-80'} fill="none" stroke="#497bd0" opacity=".7" strokeDasharray="4 5"/>
          <ellipse cx={x} cy="0" rx="6" ry="3" fill="#c5ecff"/>
        </g>)}
      </g>}
      <g transform="matrix(1 .5 0 1 -166 29)">
        {[0,9,18].map(x=><circle key={x} cx={x} cy="0" r="2.3" fill={i===0?'#92ecff':'white'}/>)}
      </g>
    </g>)}
    <path d="M279 217V99L373 65L435 96V240L366 278Z" fill={fill('bar')}/>
    <path d="M272 241L356 284L444 240" stroke="#92ade4" strokeWidth="1" fill="none" strokeDasharray="4 5"/>
    <ellipse cx="358" cy="236" rx="64" ry="12" fill="#316acc" opacity=".21" filter={fill('soft2')}/>
    <g className="hovermark">
      <image href="/brand/mark.svg" width="108" height="136" x="307" y="78"/>
    </g>
    <g fill="none" stroke="#7096d4" strokeWidth="1.4">
      <path d="M148 119H77v99l94 46"/><path d="M525 150h94v92l-119 60"/><path d="M537 434L632 387V330"/>
    </g>
    {[[78,218],[619,242],[632,387]].map(([x,y])=><g key={x}><circle cx={x} cy={y} r="6" fill="#f6faff" stroke="#7397d4"/><circle cx={x} cy={y} r="2.4" fill="#164bbf"/></g>)}
    {[[66,95,'会话','01'],[524,126,'知识','02'],[556,316,'工具','03']].map(([x,y,t,n])=><g key={t} transform={'translate('+x+' '+y+')'}>
      <rect width="96" height="39" rx="9" fill="#fff" stroke="#cdddf7"/>
      <text x="12" y="25" fontSize="12" fill="#4b7ac5" fontFamily="monospace">{n}</text><path d="M36 11v17" stroke="#cfdef5"/>
      <text x="47" y="25" fontWeight="600" fontSize="15" fill="#274f9d">{t}</text>
    </g>)}
  </svg>
}
export function Login({error=""}:{error?:string}){
  const target=location.pathname+location.search+location.hash
  return <main className="login">
    <div className="login-wrap"><header><Brand/><span className="login-company">EDone Team Space</span></header>
      <div className="login-main">
        <div className="login-text">
          <div className="login-tag"><span/>团队内部协作</div>
          <h1>{site==='work'?<>欢迎回到<br/><span>EDone Team Space</span></>:<>进入<br/><span>{domains[site].name}</span></>}</h1>
          <p>{site==='work'?'在同一个工作台查找项目资料、接续团队会话，与 Agent 协作。':domains[site].desc+'。使用企业钉钉账号继续。'}</p>
          <a className="login-action" href={'/sso/login?next='+encodeURIComponent(target)}>
            <Send size={20} strokeWidth={2.2}/>使用钉钉登录<ArrowRight size={18}/></a>
          {error?<p className="warn">{error}</p>:<div className="login-help"><ShieldCheck size={15}/>仅限EDone团队成员访问</div>}
        </div>
        <div className="login-art"><Blueprint/></div>
      </div>
      <footer><span>© {new Date().getFullYear()} EDone科技</span><span>工作台　/　{domains[site].name==='工作台'?'单点登录':domains[site].name}</span></footer>
    </div>
  </main>
}
export type PicKey='kb'|'context'|'ability'|'case'|'project'|'courses'
export function Glyph({name}:{name:PicKey}){
  const col={kb:['#2c66dd','#e6efff'],context:['#087e83','#d9f4ec'],ability:['#7242cb','#eee6ff'],case:['#b45e26','#ffeddb'],project:['#205eb3','#dfedff'],courses:['#639021','#e4f0d9']}[name]
  return <svg width="84" height="59" viewBox="0 0 84 59" className="glyph" aria-hidden="true" fill="none" strokeWidth="1.6" stroke={col[0]} strokeLinejoin="round" strokeLinecap="round">
    {name==='kb'?<g><path fill={col[1]} d="M4 12q0-4 4-4h19l7 7h29q4 0 4 4v29H5z"/><rect x="19" y="3" width="46" height="37" rx="3" transform="rotate(7 19 3)" fill="white"/>
      <path d="M26 13l26 3m-27 4 19 2"/><path d="M4 50l9-22q.5-2 4-2h56q3 0 2 3l-7 20q-1 3-4 3H6q-2 0-2-2Z" fill={col[1]}/><path d="M51 44h11" strokeWidth="3"/></g>:
    name==='context'?<g><path d="M19 14c23 0 9 16 34 16M19 46c23 0 9-16 34-16"/><rect x="3" y="5" width="27" height="17" rx="4" fill={col[1]}/><rect x="3" y="37" width="27" height="17" rx="4" fill="white"/><rect x="50" y="17" width="30" height="26" rx="5" fill={col[1]}/><path d="M10 11h12m-12 5h6m-6 27h11m-11 5h7m41-20h14m-14 5h9"/><circle cx="50" cy="30" r="2.4" fill="white"/></g>:
    name==='ability'?<g><path d="M20 17L41 6l21 11-21 12z" fill="white"/><path d="M20 17v24l21 12 21-12V17L41 29z" fill={col[1]}/><path d="M41 29v24m0-24 10 5 22-11-11-6m-21 12-10 5L9 23l11-6" fill="white"/><path d="M31 22L52 11m-8 6 5 2m-14 0 5-6" strokeWidth="2"/></g>:
    <g><rect x="11" y="7" width="54" height="42" rx="5" fill={col[1]}/><rect x="20" y="13" width="54" height="42" rx="5" fill="white"/><path d="M29 24h24M29 32h35M29 40h20"/></g>}
  </svg>
}
