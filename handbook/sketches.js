// Small illustrations show the actual information passed to the next role.
const $=id=>document.getElementById(id)
const safe=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const nn=x=>String(x).padStart(2,'0')
const icons={
  play:'M6 4l13 8-13 8Z',pause:'M7 5v14m10-14v14',chart:'M12 8v4m-7 4v-4h14v4M8 3h8v5H8zM2 16h6v5H2zm14 0h6v5h-6z',print:'M6 8V3h12v5M6 18H3V9h18v9h-3M6 14h12v7H6zM17 11h1',
  max:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',min:'M3 9h6V3m6 0v6h6m0 6h-6v6M9 21v-6H3',
  sun:'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5M17 12a5 5 0 1 0-10 0 5 5 0 1 0 10 0',moon:'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z',
  pulse:'M2 12h5l3-8 4 16 3-8h5',still:'M2 12h20',next:'M4 12h16l-6-6m6 6-6 6',prev:'M20 12H4l6-6m-6 6 6 6',more:'M5 19 19 5M6 5h13v13',
  back:'M10 5 3 12l7 7m-7-7h12a5 5 0 0 1 5 5',ok:'M4 12l5 5L20 6',help:'M12 22A10 10 0 1 1 12 2a10 10 0 0 1 0 20M9 9a3 3 0 0 1 6 0c0 3-3 3-3 5m0 3v.2',
  branch:'M6 2v20M6 13c0-9 12 3 12-9m0 0-4 3m4-3 3 3',book:'M12 6C8 3 5 4 2 4v15c4-1 7-1 10 1 3-2 6-2 10-1V4c-4-1-7-1-10 2v14',
  network:'M5 9V6h6m2 0h6v4M5 14v4h5m4 0h5v-4M2 9h6v5H2zM16 9h6v5h-6zM10 3h4v6h-4zM10 15h4v6h-4z',
  close:'M5 5l14 14M5 19 19 5',check:'M12 3l8 3v5c0 5-4 8-8 10-4-2-8-5-8-10V6ZM8 11l3 3 5-5',
  timer:'M12 22a9 9 0 1 0 0-18 9 9 0 1 0 0 18M12 8v5l4 2M9 2h6'
}
const icon=(name,w=17)=>`<svg aria-hidden="true" width="${w}" height="${w}" viewBox="0 0 24 24" fill="${name==='play'?'currentColor':'none'}" stroke="currentColor" stroke-width="${name==='pause'?3.2:1.8}" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[name]}"/></svg>`
const R=(x,y,w,h,r=7,c='var(--paper)',stroke='none')=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${c}" stroke="${stroke}"/>`
const L=(d,color='var(--wire)',width=1.5,extra='')=>`<path d="${d}" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" fill="none" ${extra}/>`
const C=(x,y,r,c='var(--accent)')=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${c}"/>`
const ink='#152b49',blue='#2858d9',faint='#d8e4f6',gray='#557092',teal='#087863',mint='#ccf7eb',amber='#ffd79b',light='#edf3ff',white='#fbfdff'
function T(x,y,value,z=14,w=650,c=ink,a='start',max=210){
  const size=[...value].reduce((r,ch)=>r+(ch.charCodeAt(0)>256?1:.57),0)*z
  return `<text x="${x}" y="${y}" font-size="${z}" font-weight="${w}" fill="${c}" text-anchor="${a}" ${size>max?'textLength="'+max+'" lengthAdjust="spacingAndGlyphs"':''}>${safe(value)}</text>`
}
const G=(children,attrs='')=>`<g ${attrs}>${children}</g>`

Object.assign(icons,{
 compute:"M5 5h14v14H5ZM9 9h6v6H9ZM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
 person:"M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21c0-5 3-7 8-7s8 2 8 7",
 file:"M5 2h9l5 5v15H5ZM14 2v6h5M8 12h8M8 16h6",
 calendar:"M3 5h18v16H3ZM3 10h18M7 2v6M17 2v6M7 14h2m3 0h4m-9 3h7",
 chat:"M3 4h18v13H10l-6 4 1-4H3ZM7 9h10M7 12h6",
 wave:"M2 10v4M6 5v14M10 8v8M14 3v18M18 6v12M22 10v4",
 desktop:"M2 4h20v13H2ZM12 17v4M7 21h10M5 8l3 2.5L5 13M11 13h6",
 class:"M3 4h18v13H3ZM12 17v4M7 21h10M7 13V9M12 13V7M17 13v-2",
 board:"M2 3h8v7H2ZM14 14h8v7h-8ZM10 6h7v8M6 10v7h8",
 poster:"M4 2h16v20H4ZM7 5h10v8H7ZM7 11l3-3 4 4 3-3M7 16h10M7 19h6",
 tool:"M3 4h7v7H3ZM14 4h7v7h-7ZM3 15h7v6H3ZM14 18h7M17.5 14.5v7",
 flag:"M5 22V3M5 4c5-4 9 4 15 0v10c-5 4-10-4-15 0",
 unlink:"M8 3v3M3 8h3m10 10v3m2-5h3M10 7l4-4a5 5 0 0 1 7 7l-4 4M7 10l-4 4a5 5 0 0 0 7 7l4-4M2 2l20 20",
 folder:"M2 6h7l3 3h10v12H2ZM2 12h20"
})
const paint=n=>'var(--'+n+')'
function sym(k,x,y,size,color){
 return G(L(icons[k]||icons.file,color,1.75),`transform="translate(${x} ${y}) scale(${size/24})"${k==='play'?' fill="'+color+'"':''}`)
}
function routeLine(d,col='mint',duration=2.7,dotted=false){
 return L(d,paint(col),1.65,`opacity=".7" marker-end="url(#arrow-${col})" ${dotted?'stroke-dasharray="4 5"':''}`)+glider(d,col,'',duration)
}
function pick(i,body){
 return G(body,`class="hit ${i===index?'on':''}" role="button" tabindex="0" data-i="${i}" aria-label="${safe(current.steps[i].act+'，'+current.steps[i].label)}" aria-pressed="${i===index}"`)
}
function sectionTitle(x,y,title,col='hint',a="start"){
 return T(x,y,title,15,660,paint(col),a,350)
}
function tag(x,y,txt,tone='hint'){
 const w=txt.length*14+17
 return G(R(x-w/2,y-12,w,24,7,paint("field"))+T(x,y+5,txt,13.2,615,paint(tone),"middle",w-10))
}
function bank(i,x,y,w,h,tone='accent',large=false){
 const s=current.steps[i],sel=i===index,bg=sel?'#cefaef':large?'url(#deep)':paint('chip'),fg=sel?'#0e3650':large?'#f5fbff':paint('front'),
 muted=sel?'#215763':large?'#caf0ee':paint('hint'),accent=sel?'#06685f':large?'#94ffe0':paint(tone)
 const cy=y+h/2,side=large?44:35,cx=x+side/2+(large?19:14),tx=x+(large?79:60)
 return pick(i,R(x,y,w,h,large?15:12,bg,sel?'#effffc':large?'#59d7be':paint("glint"))+
  R(cx-side/2,cy-side/2,side,side,10,sel?'#a6e7d6':large?'#174e63':paint('field'))+
  sym(s.kind,cx-side*.305,cy-side*.305,side*.61,accent)+
  T(tx,cy-5,s.act,large?20:18,720,fg,'start',w-(tx-x)-13)+T(tx,cy+19,s.label,14,500,muted,'start',w-(tx-x)-13))
}
function gate(i,x,y,w,h){
 const s=current.steps[i]
 return pick(i,R(x,y,w,h,h/2,i===index?'#c2f7e9':paint('edge'),paint('mint'))+
   T(x+w/2,y+h*.5+5,s.act,15,700,i===index?'#074f45':paint('mint'),'middle',w-14))
}
function overview(){
 let labels='',wires='',blocks=''
 labels+=sectionTitle(26,33,'每个人的设备与 Agent','front')+sectionTitle(324,33,'自主汇聚','mint','middle')
 labels+=sectionTitle(609,33,'EDone  ·  团队共享空间','front','middle')+sectionTitle(902,33,'按需取用','mint','middle')+sectionTitle(1022,33,'实际业务场景','front')
 const agents=['电脑  /  Codex','笔记本  /  WorkBuddy','移动端  /  千问办公','工作站  /  DeepSeek Harness']
 const palettes=[['#fbdca9','#83532e'],['#bcdfef','#234789'],['#bfefde','#14644c'],['#e6d8ff','#5a40a4']]
 for(let i=0;i<4;i++){
  const y=66+i*115,p=current.steps[i],cy=y+42
  const [a,b]=palettes[i],sel=i===index
  const x=26,fg=sel?'#112e43':paint('front'),dim=sel?'#204b5a':paint('hint')
  blocks+=pick(i,R(x,y,218,91,14,sel?'#cef7ec':paint('chip'),sel?'white':paint('glint'))+C(x+28,y+29,17,a)+sym('person',x+17,y+18,22,b)+T(x+56,y+24,p.act,17.3,730,fg)+T(x+56,y+45,p.label,13.3,500,dim,'start',149)+L(`M${x+15} ${y+57}h188`,sel?'#9ecfce':paint('weakline'),1)+T(x+15,y+78,agents[i],13.2,580,dim,'start',188))
  const ey=i<2?181:365
  wires+=routeLine(`M244 ${cy}C274 ${cy} 253 ${ey} 280 ${ey}`,'accent',2.2+i*.3)
 }
 wires+=L('M264 181V365',paint('wire'),1.4,'stroke-dasharray="3 4" opacity=".85"')
 labels+=tag(329,272,'自主选择','mint')
 blocks+=gate(4,280,160,101,42)+gate(5,280,344,101,42)
 wires+=routeLine('M381 181C415 181 388 269 438 269','mint')+routeLine('M381 365C415 365 388 269 438 269','mint')
 blocks+=R(439,57,341,461,21,'url(#paperGrad)','#e9fdff')+T(461,95,'EDone',24,800,'#154bd0')+T(754,94,'分类整理  /  按权限共享',13,660,'#37577e','end')
 const mapcol=['#e5eeff','#ffeddb','#e4f2ff','#ece7ff','#ffedda','#dcf3ed','#f5e4ed']
 const linecol=['#2657c8','#ae571a','#1a60b4','#6441a4','#a34e17','#166a56','#9f3d64']
 for(let i=0;i<7;i++){
   const p=current.steps[i+6],y=111+i*56,sel=i+6===index
   blocks+=pick(i+6,R(453,y,313,48,9,sel?'#194ebc':'#fff',sel?'#64beff':'#d9e6f0')+
    R(464,y+7,34,34,8,mapcol[i])+sym(p.kind,471,y+14,20,linecol[i])+
    T(509,y+30,p.act,17.5,760,sel?'white':'#192e4f')+T(579,y+30,p.label,14.4,560,sel?'#d9edff':'#496381','start',163)+C(750,y+24,2.8,sel?'white':linecol[i]))
 }
 wires+=routeLine('M780 270C836 270 797 181 842 181','mint')+routeLine('M780 270C836 270 797 365 842 365','mint')
 blocks+=gate(13,842,160,110,42)+gate(14,842,344,110,42)
 wires+=L('M975 181V365',paint('wire'),1.4,'stroke-dasharray="3 4" opacity=".85"')
 labels+=tag(900,272,'任选入口','mint')
 labels+=sectionTitle(896,226,'浏览 · 选作素材','hint','middle')+sectionTitle(896,410,'读取 · 接入上下文','hint','middle')
 // Keep the original numbered bookmarks when expanding the scene.
 const branches=[15,23,24,16,17,18,19,20,21,22]
 branches.forEach((step,i)=>{
   const y=52+i*48,ey=y+22,sy=i<5?181:365
   const tone=[15,19].includes(step)?'warn':'mint'
   if(step===22){
     wires+=routeLine(`M780 ${ey}H1012`,'accent',2.8)
     labels+=tag(897,ey,'模型 API','accent')
   }else wires+=routeLine(`M952 ${sy}C984 ${sy} 977 ${ey} 1012 ${ey}`,tone,2.35+i*.14)
   blocks+=bank(step,1012,y,265,44,tone)
 })
 labels+=T(649,550,'成员自主选择分享范围      ·      个人草稿保持私有      ·      获得授权后，任何成员都能在自己的业务里复用',14.5,530,paint('hint'),'middle',1100)
 return wires+blocks+labels
}
function timeline(){
 let s=sectionTitle(36,48,'项目时间线   /   依据项目日程、进度快照与复盘核对','mint')
 s+=L('M84 164H1220',paint("wire"),2)+glider('M84 164H1220','mint','',7)
 for(let i=0;i<6;i++){
  const x=30+210*i,y=i%2?202:65,cx=x+96,sel=index===i
  const p=current.steps[i],color=i===1||i===4?'warn':'mint'
  s+=L(`M${cx} 164V${i%2?202:135}`,paint(color),1.6)+C(cx,164,9,paint('field'))+C(cx,164,6,paint(color))
  s+=pick(i,R(x,y,192,72,11,sel?paint('chosen'):paint('chip'),paint('glint'))+T(cx,y+27,p.act,19,760,sel?ink:paint(color),'middle')+T(cx,y+53,p.label,14.2,520,sel?ink:paint('front'),'middle',174))
 }
 s+=routeLine('M336 274C336 337 756 337 756 275','warn',4.4,true)+tag(541,321,'以正式赛程校正原定日期','warn')
 s+=sectionTitle(36,372,'按需要分别维护','mint')
 for(let i=0;i<3;i++)s+=bank(i+6,34+i*420,399,394,101,i===2?'warn':'accent',i===2)
 return s
}
function defs(){
 return markers()+`<defs>
 <linearGradient id="deep" x2="1" y2=".8"><stop stop-color="#166289"/><stop offset="1" stop-color="#0f464c"/></linearGradient>
 <linearGradient id="paperGrad" x2=".35" y2=".95"><stop stop-color="#e6ecff"/><stop offset="1" stop-color="#d5f1eb"/></linearGradient></defs>`
}

function processScene(){
 const {shape,id,steps}=current
 let s='',a='',labels=''
 const lane=(x,y,w,h,n,detail)=>{
   s+=R(x,y,w,h,18,'var(--edge)','var(--weakline)')
   labels+=T(x+21,y+32,n,16.6,690,paint('front'),'start',w-42)
   if(detail)labels+=T(x+20,y+h-20,detail,14,520,paint('hint'),'start',w-40)
 }
 const wire=(p,c='mint',dash=false)=>s+=routeLine(p,c,2.2+p.length*.027,dash)
 const n=(i,x,y,w=267,h=85,c='accent',big=false)=>a+=bank(i,x,y,w,h,c,big)
 const label=(x,y,txt,col='hint')=>labels+=tag(x,y,txt,col)
 const note=(x,y,txt,col='hint')=>labels+=sectionTitle(x,y,txt,col,'middle')
 const stamp=(x,y,symb,txt)=>{
   a+=C(x,y,50,paint('edge'))+C(x,y,37,paint('chip'))+sym(symb,x-20,y-20,40,paint('mint'))
   note(x,y+79,txt,'mint')
 }
 if(shape==='memory'){
   lane(24,24,334,500,'01   自己记录','只保存获准留存的可见内容')
   lane(478,24,344,500,'02   发出人核对','对方只能读选中的段和常驻要求')
   lane(942,24,334,500,'03   接收人按需取用','网页可直接用，客户端需另行授权')
   n(0,44,80,294,86);n(1,44,215,294,86,'mint');n(2,44,350,294,86)
   wire('M191 166V214');wire('M191 301V349')
   wire('M338 393H380Q418 393 418 350V292Q418 255 499 255')
   label(418,324,'选段')
   note(650,130,'记忆册名称、说明与全部常驻要求','front')
   note(650,160,'加上选中段落的完整原文','mint')
   n(3,500,200,300,110,'mint',true)
   note(650,370,'单独交接，或带入协作','warn')
   note(650,400,'选段和常驻要求需逐项核对')
   wire('M800 239H847Q880 239 880 188Q880 158 961 158')
   wire('M800 271H847Q880 271 880 320Q880 364 961 364','accent',true)
   label(879,157,'网页','mint');label(879,364,'可选','accent')
   n(4,962,111,294,94,'mint');n(5,962,317,294,94)
   note(1109,262,'同一份授权，两种接收方式','front')
 }else if(shape==='collab'){
   lane(18,25,280,494,'01   项目设置与委派','选会话、纠偏与记忆段')
   lane(350,25,280,494,'02   两项交付','可并行，也可按顺序验证')
   lane(686,25,263,494,'03   独立复核人','发现差异，写明原因退回')
   lane(1002,25,280,494,'04   项目负责人','批准和执行分两次确认')
   n(0,33,100,250,87);n(1,33,319,250,94,'mint')
   wire('M158 187V318');label(158,250,'选定会话版本')
   n(2,365,100,250,87);n(3,365,319,250,94)
   wire('M283 350H300Q324 350 324 316V174Q324 143 364 143','accent')
   wire('M283 369H364','accent')
   wire('M490 187V318','accent')
   label(490,250,'可选顺序验证','accent')
   n(4,701,202,233,106,'mint',true)
   wire('M615 143Q658 143 658 181V207Q658 239 700 239')
   wire('M615 366Q658 366 658 325V302Q658 271 700 271')
   note(817,160,'两份交齐','mint')
   note(817,351,'退回后另写修改要求','front')
   n(5,1017,100,250,87,'mint');n(6,1017,319,250,94,'warn')
   wire('M934 255Q974 255 974 215V180Q974 143 1016 143')
   wire('M1142 187V318','warn');label(1142,250,'尚未写入','warn')
 }else if(shape==='revoke'){
   lane(20,23,1260,356,'撤回这条交接及其下游转交','离线端重连后补收。已收到、清理受阻和已从工作区移除是不同状态。')
   n(0,42,146,247,94,'warn');n(1,346,146,240,94,'warn')
   n(2,661,71,249,90);n(3,661,227,249,90)
   n(4,983,140,273,106,'mint',true)
   wire('M289 193H345','warn')
   wire('M586 177Q622 177 622 147Q622 116 660 116','warn')
   wire('M586 209Q622 209 622 240Q622 272 660 272','warn')
   label(623,194,'通知','warn')
   wire('M910 116Q948 116 948 145Q948 177 982 177')
   wire('M910 272Q948 272 948 240Q948 209 982 209')
   note(1120,292,'本次及下游   2 / 2 已移除','mint')
   lane(20,400,1260,130,'另一份独立授权','来源相同，授权范围单独计算')
   n(5,348,421,340,88,'accent')
   note(975,455,'如需一并收回，另选对应交接','front')
   note(975,486,'已导出的副本和外部历史需另行核实')
 }else if(shape==='rights'){
   n(0,40,218,296,114,'mint',true)
   note(188,176,'按这次要停止的行为选择','front')
   note(188,384,'三项可以分别处理','mint')
   const scope=[
    ['发出人或引用方','旧引用停用，按工作区查回执'],
    ['成果作者','关联验证、复核与待执行操作失效'],
    ['项目负责人','已有阅读权和有效成果可以保留']
   ]
   scope.forEach(([role,action],i)=>{
    const cy=106+169*i,color=['accent','mint','warn'][i]
    wire('M336 275C419 275 401 '+cy+' 500 '+cy,color)
    n(i+1,501,cy-51,342,102,color)
    a+=T(888,cy-9,role,18,720,paint(color))+T(888,cy+21,action,16,540,paint('front'),'start',370)
   })
 }else if(shape==='choices'){
   // Fan out by the user's intended task. Each destination stands on its own.
   const count=steps.length-1,gap=115,first=275-(count-1)*gap/2
   n(0,65,211,306,128,'mint',true)
   note(218,177,'从当前需要出发','mint')
   note(218,386,'选中一个方向查看做法与入口')
   for(let i=1;i<steps.length;i++){
     const y=first+(i-1)*gap,c=i%2?'accent':'mint'
     wire('M371 275C517 275 467 '+y+' 609 '+y,c)
     n(i,610,y-44,318,88,c)
     labels+=T(957,y-3,steps[i].tool.split(' · ')[0],17,680,paint(c),'start',310)
     labels+=T(957,y+23,steps[i].tool.split(' · ').slice(1).join(' / '),14,510,paint('hint'),'start',310)
   }
 }else if(shape==='compute'){
   lane(24,24,324,500,'01   调用入口','同一成员跨入口共用个人额度')
   lane(478,24,344,500,'02   EDone Team Space · 算力中心','一笔用量检查三层上限，超限即提示')
   lane(952,24,324,500,'03   模型服务与回执','由团队承担上游费用，成员无需充值')
   n(0,46,81,280,88);n(1,46,220,280,88);n(2,46,359,280,88)
   n(3,500,81,300,88,'mint',true);n(4,500,220,300,88,'mint');n(5,500,359,300,88,'mint')
   n(6,974,359,280,88,'mint',true);n(7,974,220,280,88);n(8,974,81,280,88,'mint')
   wire('M326 125H499','accent');label(413,125,'站内会话')
   wire('M326 264C416 264 385 145 499 145','accent');label(405,216,'个人密钥')
   wire('M326 403C473 403 402 165 499 165','accent');label(424,324,'课堂签名')
   wire('M650 169V219');wire('M650 308V358')
   wire('M800 403H973');label(887,403,'通过后转发','mint')
   wire('M1114 359V309');wire('M1114 220V170')
   wire('M974 125H801','warn',true);label(887,125,'更新用量','warn')
 }else if(shape==='cycle'){
   lane(31,30,305,481,'规则与执行路径','团队共用标准，个人安排触发')
   n(0,50,106,267,99);n(1,50,343,267,98);wire('M184 205V342');label(184,274,'约束允许的步骤')
   n(2,427,50,249);n(3,832,50,256)
   n(4,930,227,335,98,'mint',true)
   n(5,789,415,267,92);n(6,398,415,275,92,'warn')
   n(7,407,234,276,91)
   wire('M317 392C379 392 350 93 426 93','accent')
   wire('M676 92H831');label(751,92,'条件满足')
   wire('M1088 92Q1140 92 1140 152V226')
   wire('M1098 325Q1098 369 1004 414');label(1112,376,'批准','mint')
   wire('M790 460H730Q700 460 700 402V365Q700 342 635 325','mint')
   wire('M550 234V136','accent',true);label(550,181,'新任务')
   wire('M930 281H845C788 281 848 372 712 370H567Q545 370 545 414','warn')
   label(802,369,'拒绝或检查未过','warn')
   wire('M397 460Q363 460 366 411V199Q366 150 456 134','warn',true)
   stamp(763,190,'timer','保留进度，等人决定')
 }else if(shape==='handoff'){
   lane(24,31,323,495,'上游主动披露','可以只选一种，也可以组合使用')
   ;[0,1,2].forEach((v,i)=>{n(i,44,93+i*136,283,90);wire(`M327 ${138+136*i}C398 ${138+136*i} 352 268 429 268`,'accent')})
   n(3,430,213,299,110,'mint',true);label(584,349,'仅看已披露版本','mint')
   n(4,880,195,326,110,'mint',true)
   wire('M729 268H879');label(801,268,'本人确认')
   wire('M1042 195V137');n(5,899,48,286,89);note(1117,167,'预检后拉取')
   wire('M1042 305V411','warn');n(6,899,412,286,89,'warn');label(1042,360,'不再需要时','warn')
   stamp(580,97,'check','核对来源与授权范围')
   a+=T(588,449,'可另建主题画布共同整理',16,620,paint('front'),'middle',300)+T(588,478,'共享资料关系，个人单独引用',14,520,paint('hint'),'middle',330)
 }else if(shape==='topic'||shape==='studio'){
   const team=shape==='topic'
   lane(25,29,715,491,team?'同一张主题画布   /   示例议题':'个人创作画布   /   私有',team?'连线说明材料关系，不改变个人 Agent 的上下文':'在个人画布里向对话卡连线，需要本人确认')
   n(0,48,87,262);n(1,48,230,262);n(2,48,373,262);n(3,413,215,302,112,'mint',true)
   wire('M311 129C372 129 347 238 412 238');wire('M311 272H412');wire('M311 415C370 415 353 304 412 304')
   label(360,166,team?'支持假设':'限定范围');label(363,272,team?'补充证据':'提出问题');label(362,373,team?'校对原话':'参考原文')
   if(team){
    n(4,949,87,307,94);n(5,949,351,307,95,'mint')
    wire('M715 252C874 252 798 134 948 134','accent');wire('M715 291C871 291 817 398 948 398')
    label(839,177,'共同整理');label(844,367,'个人选取','mint')
    note(1087,260,'同一份来源，两种用途','front')
    note(1087,289,'团队关系  ≠  个人引用')
   }else{
    n(4,938,219,313,107,'mint');wire('M715 272H937');label(829,272,'自己的 Agent')
    wire('M1091 326V413Q1091 458 1034 458H616Q553 458 553 328','warn',true)
    label(879,458,'继续追问与纠偏','warn')
    stamp(1090,89,'desktop','按本人授权执行')
   }
 }else if(shape==='fork'||shape==='fan'){
   const three=shape==='fan',end=three?['按当前任务取用','验收要求与工具权限均需确认']:['按需要分开使用','']
   const names={evidence:['知识库','核对原件、页码与适用范围','按需选用，不要求全部执行'],standard:['知识来源','取用前先核对原文','确认最终规则与可用工具'],publish:['知识转案例','原文只作内部证据','团队浏览与访客展示分开'],service:['能力共享','只公开接入说明','由使用者独立授权'],permit:['统一授权','只分配实际需要的工具','查询记录或撤销连接'],correction:['原始记录','逐条定位用户纠偏','保留原件，分支独立']}
   const [from,detail,dest]=names[id]
   lane(824,31,446,483,dest,three?'点击任一项，查看操作与出处':'')
   n(0,37,217,266,96);n(1,421,205,303,120,'mint',true)
   note(170,180,from,'front');note(573,363,detail)
   wire('M303 265H420');label(361,265,id==='standard'?'取原文':id==='permit'?'授权':'核对')
   for(let j=2;j<steps.length;j++){
    const y=three?94+(j-2)*134:131+(j-2)*187
    n(j,913,y,325,94,j===steps.length-1?'mint':'accent')
    wire(`M724 264C816 264 792 ${y+47} 912 ${y+47}`,j===steps.length-1?'mint':'accent')
   }
   if(id==='publish')labels+=tag(817,317,'另行审稿','warn')
   if(id==='standard')labels+=tag(801,314,'保存确认','warn')
   stamp(163,406,steps[0].kind,id==='evidence'?'查证优先':id==='publish'?'保留适用边界':id==='permit'?'身份与设备':'按用途选择')
 }else{
   const gate=shape==='gate'
   const captions={minutes:['核对授权','同源双发布','共同管理'],skill:['复核上架','由使用者选择','项目复用'],oauth:['确认客户端','任选其一','最小授权'],class:['确认入口','同一场次','统一回看'],guest:['删去内情','核对访客范围','按期限收回'],grade:['发放素材','按任务收取','按需回看'],quality:['设置规则','严格检查','依据结果分流']}
   const h=captions[id]
   if(gate){
    n(0,36,97,268,98);n(1,36,361,268,98)
    wire('M170 195V360','accent');label(170,278,h[0])
    n(2,461,214,315,111,'mint',true);wire('M304 410C403 410 357 269 460 269')
    note(621,184,h[1],'mint')
    n(3,953,96,303,99);n(4,953,362,303,99,'warn')
    wire('M776 261C882 261 834 146 952 146')
    if(id==='quality'){wire('M776 274C882 274 834 412 952 412','warn');label(850,192,'通过','mint');label(848,367,'未通过','warn')
      wire('M1104 461V489Q1104 513 1070 513H226Q172 513 172 459','warn',true);label(631,513,'补证后重新运行','warn')
    }else{wire('M1105 195V361','warn');label(1104,278,h[2],'warn')}
   }else{
    n(0,31,220,235,90);n(1,353,210,252,110,'mint',true)
    wire('M266 266H352','accent');label(310,266,h[0])
    note(477,178,h[1],'mint')
    n(2,720,83,263,90);n(3,720,357,263,90,'mint')
    wire('M605 256C663 256 638 128 719 128','accent');wire('M605 276C663 276 638 402 719 402')
    n(4,1033,221,245,92)
    wire('M983 128Q1155 128 1155 220','accent');wire('M983 402Q1155 402 1155 314')
    label(1155,177,h[2])
    if(id==='class'){wire('M849 173V356','warn');label(849,265,'任务下发','warn')}
    if(id==='minutes'){wire('M1155 402Q1155 502 1018 502H543Q480 502 480 321','warn',true);label(719,502,'发布人修订或撤回','warn')}
    if(id==='skill'||id==='oauth')stamp(455,405,'check',id==='oauth'?'凭证不进聊天':'按需获取，先验证')
   }
 }
 return s+a+labels
}
function visual(){
 const v=current.shape
 const drawing=v==='overview'?overview():v==='timeline'?timeline():processScene()
 return `<svg class="scene" aria-label="${safe(current.name)}" role="group" viewBox="0 0 1300 ${v==='overview'?574:550}">${defs()+drawing}</svg>`
}
