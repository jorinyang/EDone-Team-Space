const groups=Array.from(new Set(ROUTES.map(r=>r.group)))
const lookup=id=>ROUTES.find(r=>r.id===id)||ROUTES[0]
let current=ROUTES[0],index=-1,expanded=false,model=false,node='harness',failure=false,timer=0
let motion=!matchMedia('(prefers-reduced-motion: reduce)').matches
const pressed=(b,val)=>b.setAttribute('aria-pressed',String(val))
const toggle=(id,k,label)=>{
 const el=$(id);el.title=label;el.setAttribute('aria-label',label);el.innerHTML=icon(k)
}
function go(id,n=-1,detail=false){
 const v=lookup(id)
 return '#'+v.id+(n>=0?'/'+(n+1):'')+(detail?'/info':'')
}
function reset(){
 clearInterval(timer);timer=0
}
function chapter(s){
 if(s.dest){
  const work={memory:['文件记忆','memory'],incoming:['收到的交接','memory&view=incoming'],
    outgoing:['发出的交接','memory&view=outgoing'],removals:['撤回回执','memory&view=removals'],collab:['智能体协作','collab']}[s.dest]
  if(work){
   const [name,tab]=work
   if(location.protocol!=='https:'||!location.hostname.startsWith('work.'))return '<span>工作台 → '+name+'</span>'
   return '<a class="goto" target="_top" href="/?tab='+safe(tab)+'">打开'+name+' '+icon('more',14)+'</a>'
  }
  const label={skills:'Skill 库',services:'MCP 服务',oss:'开源项目',contest:'标准 AI 大赛运营套件',catering:'标准餐饮行业技能包',tokens:'管理个人令牌'}[s.dest]
  const path={skills:'?tab=skill',services:'?tab=mcp',oss:'?tab=oss',contest:'?tab=mcp&connector=edone-contest',catering:'?tab=mcp&connector=edone-catering',tokens:'?tab=tokens'}[s.dest]
  const site=s.dest==='tokens'?'mcp':'ability'
  if(!location.hostname.startsWith('work.')||location.protocol!=='https:')return '<span>'+(site==='mcp'?'MCP 管理后台':'能力共享中心')+' → '+label+'</span>'
  const url=new URL('/sso/login',location.origin)
  url.hostname=site+location.hostname.slice(4)
  url.searchParams.set('next','/'+path)
  return '<a class="goto" target="_top" href="'+safe(url.href)+'">'+label+' '+icon('more',14)+'</a>'
 }
 if(s.entry){
  const label={mine:'打开我的算力',keys:'管理个人密钥',team:'团队管理（管理员）',models:'模型与通道（管理员）'}[s.entry]
  if(location.pathname!=='/compute/flows'||location.protocol==='file:')return `<span>工作台 → 算力中心 → ${label}</span>`
  return `<a class="goto" target="_top" href="/compute?tab=${s.entry}">${label} ${icon('more',14)}</a>`
 }
 const [ch,step]=s.ref.split('.')
 return PAIRED?`<a class="goto" href="index.html#ch=${ch}&amp;step=${step}">查看操作 ${icon('more',14)}</a>`:""
}
function link(r,label,extra=''){
 return `<a class="jump" href="#${r.id}" ${extra}>${safe(label)}${icon('more',13)}</a>`
}
function positioned(){
 const item=$('stage').querySelector('.hit[aria-pressed=true]')
 if(!item)return
 const r=item.getBoundingClientRect(),container=$('stage'),e=container.getBoundingClientRect()
 if(r.right>e.right||r.left<e.left)container.scrollTo({left:container.scrollLeft+r.left-e.left+(r.width-e.width)/2,behavior:motion?'smooth':'auto'})
}
function card(s,i){
 return `<button class="focus" data-i="${i}" aria-pressed="${i===index}">${icon(s.kind,18)}<span>${safe(s.act)}<small>${safe(s.label)}</small></span>${icon('more',14)}</button>`
}
function centerNavigation(){
 for(const k of ['chapters','scenarios','nodes']){
  const c=$(k),a=c.querySelector('[aria-pressed=true]')
  if(a&&c.clientWidth)c.scrollLeft+=a.getBoundingClientRect().left-c.getBoundingClientRect().left-(c.clientWidth-a.clientWidth)/2
 }
}
function draw(nav=false){
 const route=current,sc=route.steps,step=sc[index],pan=route.shape==='overview'
 const modelInfo=MODEL.find(v=>v[0]===node)
 const siblings=ROUTES.filter(s=>s.group===route.group)
 if(nav){
  $('chapters').innerHTML=groups.map(g=>`<button data-route="${ROUTES.find(r=>r.group===g).id}" aria-pressed="${g===route.group}">${g}</button>`).join('')
  $('scenarios').innerHTML=siblings.map(v=>`<button data-route="${v.id}" aria-pressed="${v===route}">${v.name}</button>`).join('')
  $('scenarios').hidden=siblings.length===1
  $('index').innerHTML=groups.slice(1).map(g=>`<div><b>${g}</b>${ROUTES.filter(v=>v.group===g).map(v=>link(v,v.name,v===route?'aria-current="page"':'')).join('')}</div>`).join('')
  $('stage').scrollLeft=0
 }
 const heading=model?'协作结构图':pan?'协作全景':route.group
 document.title='EDone · '+(model?'协作结构图':pan?'协作全景':route.name)
 $('title').textContent=heading
 $('scenarios').hidden=model||siblings.length<2
 $('arch').innerHTML=icon(model?'back':'chart')+(model?'返回业务图':'协作结构图')
 $('play').innerHTML=icon(timer?'pause':'play')+(timer?'暂停讲解':'播放讲解')
 pressed($('play'),!!timer);pressed($('arch'),model)
 $('alternate').hidden=model
 $('alternate').textContent=failure?'返回图解':pan?'共享边界':'遇到问题'
 pressed($('alternate'),failure)
 $('tag').textContent=model?'组成关系':failure?'出现分支':pan?'协作方式':'业务场景'
 $('brief').textContent=model?'算力中心按成员权限支持站内应用与课堂，统一检查人民币限额。标准约束工作流和知识。':failure?route.stop:route.goal
 const clear=document.documentElement.classList.contains('light')
 toggle('theme',clear?'moon':'sun',clear?'切换深色图':'切换浅色图')
 toggle('move',motion?'pulse':'still',motion?'关闭流动效果':'开启流动效果')
 const left=$('stage').scrollLeft
 $('stage').innerHTML=model?dependencyModel():visual()
 $('stage').scrollLeft=left
 if(!nav||index>=0||model)positioned()
 const intro=model?modelInfo[1]:failure?'应对方法':step?.act||route.name
 const detail=model?modelInfo[6]:failure?route.fix:step?.op||(pan?'左侧成员从自己的设备汇聚资料，中间按七类整理，右侧按任务取用。点选任一项看具体做法。':'点击图中对象，查看这一环节的操作、证据和边界。')
 $('line').innerHTML=`<strong>${safe(intro)}</strong><span>${safe(detail)}</span>`
 $('detail').innerHTML=icon(expanded?'close':'more',14)+(expanded?'收起说明':'展开说明')
 pressed($('detail'),expanded)
 $('facts').hidden=!expanded
 const sel=step||sc[0]
 $('facts').innerHTML=model?`<h3>${modelInfo[1]} · ${modelInfo[2]}</h3><div class="links">${linksFor(node)}${link(lookup(modelInfo[7]),'查看相关业务')}</div>`:
   `<div class="factrow"><div><small>${safe(sel.tool)}</small><h3>${safe(sel.act)} · ${safe(sel.label)}</h3><p>${safe(sel.op)}</p></div><div class="links">${sel.go?link(lookup(sel.go),lookup(sel.go).name):''}${chapter(sel)}</div></div><p class="edge-case"><b>${safe(route.stop)}</b> ${safe(route.fix)}</p>`
 $('nodes').innerHTML=model?'':sc.map(card).join('')
 centerNavigation()
 $('under').classList.toggle('noted',expanded)
 $('kind').textContent=model?'查看结构关系':pan?'选择要处理的事':'图中对象与操作'
 $('counter').textContent=model?'':pan?'可独立使用':route.name
 $('related').innerHTML=model?MODEL.map(x=>`<button data-hub="${x[0]}" aria-pressed="${x[0]===node}">${x[1]}<small>${x[2]}</small></button>`).join(''):pan?sc.slice(15).map(s=>link(lookup(s.go),s.act)).join(''):sc.map(card).join('')
 $('pager').innerHTML=`<button data-prev title="上一个对象" aria-label="上一个对象">${icon('prev')}</button><button data-next title="下一个对象" aria-label="下一个对象">${icon('next')}</button>`
}
function show(i,details=false,keep=false){
 if(!keep)reset()
 failure=false
 if(model)node=MODEL[(i+MODEL.length)%MODEL.length][0]
 else index=Math.max(-1,Math.min(i,current.steps.length-1))
 expanded=details
 if(!model)history.replaceState(null,'',go(current.id,index,details))
 draw()
}
function advance(d,manual=false){
 const p=model?MODEL.findIndex(v=>v[0]===node):index
 const n=model?MODEL.length:current.steps.length
 if(!manual&&p===n-1){reset();draw();return}
 show(p<0?(d>0?0:n-1):(p+d+n)%n,manual&&expanded,!manual)
}
function load(){
 reset()
 const [key,pos,view]=location.hash.slice(1).split('/')
 current=lookup(key==='day'?'meeting':key)
 index=Number(pos)>0&&Number(pos)<=current.steps.length&&Number.isInteger(Number(pos))?Number(pos)-1:-1
 expanded=view==='info';model=false;failure=false
 draw(true)
 if(expanded)$("facts").scrollIntoView({block:'nearest'})
}
function visit(id){
 if(location.hash==='#'+id)load();else location.hash='#'+id
 window.scrollTo({top:0,behavior:motion?'smooth':'auto'})
}
document.addEventListener('click',e=>{
 const el=e.target.closest('button,[data-i],[data-hub],a')
 if(!el)return
 if(el.hasAttribute('data-hub')){
  reset();node=el.dataset.hub;expanded=true;failure=false;draw()
 }else if(el.hasAttribute('data-route'))visit(el.dataset.route)
 else if(el.hasAttribute('data-i')){
    const i=Number(el.dataset.i)
    show(i,true)
    if(el.closest('#nodes'))$('line').scrollIntoView({block:'nearest'})
    if(el.closest('#related'))$('board').scrollIntoView({block:'start',behavior:motion?'smooth':'auto'})
    if(e.detail===0)$('stage').querySelector('[data-i="'+i+'"]')?.focus({preventScroll:true})
 }else if(el.hasAttribute('data-prev'))advance(-1,true)
 else if(el.hasAttribute('data-next'))advance(1,true)
 else if(el.matches('a[href^="#"]')&&!e.ctrlKey&&!e.metaKey){
    e.preventDefault();visit(el.getAttribute("href").slice(1))
 }
})
$('arch').onclick=()=>{reset();model=!model;node=current.id==='compute'?'compute':'harness';expanded=model&&node==='compute';failure=false;draw(true)}
$('detail').onclick=()=>{reset();expanded=!expanded;if(index<0&&!model)index=0;draw();if(expanded)$('facts').scrollIntoView({block:'nearest',behavior:motion?'smooth':'auto'})}
$('theme').onclick=()=>{document.documentElement.classList.toggle("light");draw()}
$('move').onclick=()=>{motion=!motion;draw()}
$('alternate').onclick=()=>{reset();failure=!failure;expanded=failure;draw()}
$('play').onclick=()=>{
 if(timer){reset();draw();return}
 if(model)node=MODEL[0][0];else if(index<0||index===current.steps.length-1)index=0
 expanded=false;failure=false
 timer=setInterval(()=>advance(1),4900);draw()
}
$('max').onclick=async()=>{
 try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen()}catch{document.body.classList.toggle('wide')}
}
function resize(){toggle("max",document.fullscreenElement?'min':'max',document.fullscreenElement?'退出全屏':'全屏')}
$('print').innerHTML=icon('print',15)+'打印'
$('print').onclick=()=>{reset();draw();print()}
$('handbook').hidden=!PAIRED
addEventListener('fullscreenchange',resize)
addEventListener('resize',centerNavigation)
addEventListener('hashchange',load)
addEventListener('keydown',e=>{
 if(e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return
 if(e.key==='Escape'){if(model)$('arch').click();else{reset();failure=false;expanded=false;draw()}}
 if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();advance(e.key==='ArrowLeft'?-1:1,true)}
 if((e.key==='Enter'||e.key===' ')&&e.target.closest('svg .hit')){e.preventDefault();e.target.closest('.hit').dispatchEvent(new MouseEvent('click',{bubbles:true}))}
})
document.addEventListener('visibilitychange',()=>{if(document.hidden&&timer){reset();draw()}})
resize();load()
