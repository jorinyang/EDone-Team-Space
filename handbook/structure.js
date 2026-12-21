// The coordinates describe the original dependency graph, not a sequence of screens.
const MODEL=[
 ['spec','标准','SPEC',179,55,'目标、必填项、准入条件','规定哪些资料可以使用、流程能调用哪些工具、在什么条件下需要停止。标准更新后，旧流程先停用并重新复核。','standard',1],
 ['workflow','工作流','Workflow',1061,55,'路径、触发、人工节点','在标准允许的范围里安排读取、判断与复核次序。写入前由登录网页的负责人核对参数。','loop',1],
 ['loop','执行循环','Loop',620,147,'执行、等待、复查','接收手动、时间或受支持的写入事件，运行到下一个节点，等待人工批准或返回结果。','loop',2],
 ['knowledge','知识库','Knowledge',133,251,'资料、听记、可查出处','保留资料出处。上传后可用算力中心清洗选定文字，原件与整理稿保存到个人素材卡。','evidence',1],
 ['context','上下文','Context',381,308,'选定材料、版本与回执','选定可读的资料与会话版本，可调用算力中心识别目标与证据缺口。按接收端窗口同步。','version',2],
 ['harness','协作框架','Harness',620,308,'人和 Agent 围绕目标协作','上下文回答依据是什么，连接器决定能调用什么，循环规定下一步怎么走。执行结果回到业务记录供下一次使用。','meeting',6],
 ['connect','连接器','Connect',859,308,'身份、授权、调用入口','企业身份决定谁能做，MCP 授权再收窄这一次连接能调用的能力。查看清单、按需读取说明、执行工具。','oauth',2],
 ['mcp','工具与服务','MCP',1107,251,'技能、服务、业务工具','将知识、项目和课程能力按最小操作注册。共享第三方入口后仍须由使用者独立授权。','service',1],
 ['session','会话','Session',212,473,'输入、纠偏、答复与成果','逐条保留用户输入、纠偏、可见的阶段成果和正式答复。作者决定公开范围。','correction',0],
 ['compute','算力中心','Compute',620,473,'模型授权、限额与用量','知识清洗、上下文识别、课堂和个人工具按 EDone 成员授权。EDone 通过私有 Sub2API 调用 DeepSeek。每次只记一笔，三层检查，超限提示。','compute',3],
 ['im','交互入口','IM / Web',1028,473,'网页、钉钉、Agent 客户端','从浏览器、钉钉身份与已接入客户端发起协作。图中 IM 表示入口这一职责，未接入的渠道不会自动同步消息。','oauth',0]
]
const ARCS=[
 ['spec','workflow','M278 55H962',620,54,'约束步骤'],
 ['spec','knowledge','M165 98L140 208',150,156,'资料标准'],
 ['spec','loop','M238 98C300 150 385 147 521 147',380,143,'限定执行'],
 ['workflow','loop','M1002 98C940 150 855 147 719 147',859,143,'指定路径'],
 ['loop','harness','M620 190V265',620,227,'驱动下一步'],
 ['knowledge','context','M232 241Q310 221 350 265',302,235,'选取原文'],
 ['knowledge','session','M109 294C109 365 175 391 178 430',132,365,'引用资料'],
 ['session','context','M259 430Q290 393 372 351',311,390,'交接版本'],
 ['context','harness','M480 308H521',0,0,''],
 ['connect','harness','M760 308H719',0,0,''],
 ['mcp','connect','M1008 241Q930 221 890 265',938,235,'注册能力'],
 ['im','connect','M981 430Q950 393 868 351',929,390,'接入请求'],
 ['im','mcp','M1062 430C1065 391 1131 365 1131 294',1108,365,'调用工具'],
 ['mcp','workflow','M1100 208L1075 98',1090,156,'提供步骤'],
 ['im','compute','M929 473H719',824,473,'发起模型调用'],
 ['connect','compute','M819 351Q819 400 670 430',774,391,'核对身份与授权'],
 ['context','compute','M421 351Q421 400 570 430',467,391,'清洗与识别'],
 ['compute','harness','M620 430V351',620,390,'返回模型结果'],
 ['session','im','M275 516Q315 558 390 558H850Q925 558 965 516',620,558,'会话在入口中接续']
]
const family=[
 ['证据从哪里来','knowledge','依据可追溯到知识和会话'],
 ['如何接入工具','connect','入口、服务与当前授权'],
 ['按什么规则执行','loop','规范、流程与人工复核'],
 ['如何交付结果','harness','三部分在同一任务上汇合']
]
function markers(){
 return `<defs>${['muted','mint','warn','accent'].map(v=>`<marker id="arrow-${v}" markerWidth="8" markerHeight="8" orient="auto-start-reverse" refX="6.2" refY="3"><path d="M1 .5L6.2 3 1 5.5" stroke="var(--${v})" stroke-width="1.45" fill="none" stroke-linejoin="round"/></marker>`).join('')}</defs>`
}
function glider(path,day,cls='',duration=2.3){
 if(!motion)return ''
 return G([5.6,2.6].map((r,i)=>`<circle r="${r}" fill="var(--${day})" opacity="${i?1:.22}"><animateMotion dur="${duration}s" path="${path}" repeatCount="indefinite"/></circle>`).join(''),`class="glider ${cls}"`)
}
function dependencyModel(){
 const linked=new Set([node]),selected=node!=='harness'
 let lines='',tags=''
 for(const [u,v,path,x,y,label] of ARCS){
   let on=!selected||u===node||v===node
   let c=on?(v===node?'warn':u===node?'mint':'accent'):'muted'
   if(on){linked.add(u);linked.add(v)}
   lines+=G(L(path,`var(--${c})`,on?1.9:1.2,`marker-end="url(#arrow-${c})"`)+(on?glider(path,c,'',1.6+path.length/32):''),`opacity="${on?.85:.32}"`)
   if(label){
    const width=label.length*14+20
    tags+=G(R(x-width/2,y-11,width,22,6,'var(--field)')+T(x,y+5,label,13,560,'var(--'+(on?'front':'muted')+')','middle'),`opacity="${on?1:.68}"`)
   }
 }
 const units=MODEL.map(([id,title,en,x,y,note])=>{
    const on=id===node,related=linked.has(id),f=on?'#0b2945':'var(--front)',hint=on?'#254367':'var(--hint)'
    return G(R(x-98,y-42,196,84,12,on?'var(--chosen)':'var(--chip)',on?'var(--mint)':'var(--glint)')+
      T(x-80,y-19,en,12,780,on?'#314f71':'var(--accent)')+
      T(x-80,y+5,title,20,780,f)+T(x-80,y+28,note,13,570,hint,'start',166)+
      C(x+77,y-21,4,on?'#3265c1':'var(--mint)'),`class="hit hub" opacity="${related?1:.65}" role="button" tabindex="0" data-hub="${id}" aria-label="${safe(title)}" aria-pressed="${on}"`)
 }).join('')
 return `<div class="archview"><svg aria-label="标准、知识、会话、入口、工具、算力中心与协作框架之间的关系" role="group" viewBox="0 0 1240 585">${markers()+lines+tags+units}</svg></div><div class="mobile-hubs">${MODEL.map(v=>`<button data-hub="${v[0]}" aria-pressed="${node===v[0]}">${v[1]}</button>`).join('')}</div>`
}
function linksFor(key){
 let id=x=>MODEL.find(v=>v[0]===x)[1]
 const li=ARCS.filter(([a,b])=>a===key||b===key)
 return li.map(([a,b,,,,label])=>`<button data-hub="${a===key?b:a}">${id(a)} <span>${label||'参与协作'} →</span> ${id(b)}</button>`).join('')
}
