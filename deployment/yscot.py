"""Install the upstream MIT release with a small auditable EDone identity overlay."""
from pathlib import Path
import hashlib,tarfile,sys,subprocess,os,re
archive=Path(sys.argv[1]);dest=Path(sys.argv[2])
def require(value):
    if not value:raise RuntimeError('YSCOT source mismatch; inspect before applying the identity overlay.')
require(hashlib.sha256(archive.read_bytes()).hexdigest()=='852620f75535b045df0d2c54875432d668adfd289672f794257808e1ab7969be')
dest.mkdir(exist_ok=True,parents=True)
with tarfile.open(archive) as z:z.extractall(dest,filter='data')
root=dest/'templates'
server=root/'server.mjs'
home=root/'home.html'
lines=server.read_text(encoding='utf8').splitlines()
def patch(n,segment,replacement):
    require(segment in lines[n-1])
    lines[n-1]=lines[n-1].replace(segment,replacement)
def line(n,segment,value):
    require(segment in lines[n-1]);lines[n-1]=value
line(15,'const DATA_DIR',"const DATA_DIR=process.env.EDONE_COURSE_DATA || '/srv/edone/courses';")
line(27,'const SESSION_SECRET',"""const SESSION_SECRET=process.env.EDONE_YSCOT_SECRET;
if(!SESSION_SECRET||SESSION_SECRET.length<48) throw Error('Missing EDone bridge configuration');""")
line(34,'function setTeacherCookie','function setTeacherCookie(){}')
line(35,'function getCookieTeacher',r"""function getCookieTeacher(req){
  try{
    const [body,sig]=String(req.headers['x-edone-teacher']||'').split('.');
    const valid=crypto.createHmac('sha256',SESSION_SECRET).update(body).digest();
    if(!sig || !/^[a-f0-9]{64}$/.test(sig) || !crypto.timingSafeEqual(valid,Buffer.from(sig,'hex'))) return null;
    const u=JSON.parse(Buffer.from(body,'base64url').toString('utf8'));
    if(!u.id || !u.name || !u.exp || u.exp<=Date.now()/1000 || u.exp>Date.now()/1000+45)return null;
    return u
  }catch{return null}
}""")
line(37,'function getTeacher','function getTeacher(req){return getCookieTeacher(req)}')
line(53,'function freshTeacher','function freshTeacher(t){return t}')
# The same overlay is used by the isolated test and the live service. A site
# opts in via bridge.env; in managed mode a rejected call never tries a legacy
# vendor key. The gateway credential never enters the Node process.
patch(93,'const requestCtx = new AsyncLocalStorage();',r"""const requestCtx = new AsyncLocalStorage();
const edoneCompute=process.env.EDONE_COMPUTE_COURSES==='1';
const edonePending=new Set();
async function edoneModelCall(payload){
  const context=requestCtx.getStore();
  const caller=context?.edone;
  if(context?.denied)throw Error(context.denied.message);
  if(!caller || caller.via!=='web')throw Error('请使用已授权的课堂账号');
  const body=JSON.stringify({uid:caller.id,room:ctxRoom(),feature:context.feature,body:payload});
  const ts=Math.floor(Date.now()/1000);
  const nonce=crypto.randomBytes(16).toString('hex');
  const sig=crypto.createHmac('sha256',SESSION_SECRET)
    .update('course-compute-v1.'+ts+'.'+nonce+'.'+body).digest('hex');
  const port=Number(process.env.EDONE_COMPUTE_PORT||8720);
  if(!Number.isInteger(port)||port<1||port>65535)throw Error('算力中心端口未配置');
  // Node fetch rewrites Host to the loopback address. Use the HTTP client
  // so the same virtual-host check stays in force on the private endpoint.
  const reply=await new Promise((resolve,reject)=>{
    const request=http.request({hostname:'127.0.0.1',port,path:'/__compute/course',
      method:'POST',signal:AbortSignal.timeout(160000),
      headers:{Host:'courses.team.example.test','Content-Type':'application/json','Content-Length':Buffer.byteLength(body),
        'X-EDone-Internal':'course-v1','X-EDone-Compute':ts+'.'+nonce+'.'+sig}},res=>{
          const buffers=[];let size=0;
          res.on('error',reject);
          res.on('data',chunk=>{
            size+=chunk.length;
            if(size>16*1024*1024)res.destroy(Error('模型回复过大'));else buffers.push(chunk);
          });
          res.on('end',()=>{
            if(!res.complete)return reject(Error('算力中心响应中断'));
            const text=Buffer.concat(buffers).toString('utf8');
            resolve({ok:res.statusCode===200,status:res.statusCode,
              text:async()=>text,json:async()=>JSON.parse(text)});
          });
        });
    request.on('error',reject);
    request.end(body);
  });
  if(!reply.ok){
    const err=await reply.json().catch(()=>({}));
    const message='算力中心 · '+(err.error?.message||'调用失败，请检查权限与剩余额度');
    if([401,403,429].includes(reply.status)){
      context.denied={status:reply.status,message,quota:err.error?.quota};
    }
    throw Error(message);
  }
  return reply;
}""")
patch(203,"if(!state.config.model.apiKey", "if(!edoneCompute && !state.config.model.apiKey")
patch(267,'function modelCfg(){',"""function modelCfg(){
  if(edoneCompute)return {base:'',model:'算力中心',key:'managed'};""")
patch(277,'const r=await fetch(', 'const r=edoneCompute?await edoneModelCall(payload):await fetch(')
# A reasoning-only completion is not a final answer. Never turn hidden
# reasoning, ratios such as 75/100, or several numbers into a grade.
patch(282,"_msg.content||_msg.reasoning_content||''",
      "edoneCompute?(typeof _msg.content==='string'?_msg.content:''):(_msg.content||_msg.reasoning_content||'')")
patch(290,"const n=parseInt",r"""if(edoneCompute){
    const grade=String(r.content).trim();
    return /^(?:100|[1-9]?[0-9])$/.test(grade)?Number(grade):null;
  }
  const n=parseInt""")
# Stop on a managed rejection. Only retry an intentionally empty success.
# Do not create a partial course package after quota or permission failure.
patch(780,"if(r.ok", "if(edoneCompute&&!r.ok)return {err:r.error}; if(r.ok")
patch(783,'return {text:',"""if(edoneCompute&&!String(r.content||'').trim())return {err:'算力中心未返回文本'};
  return {text:""")
for n,i in ((1330,1),(1331,2),(1332,3),(1333,4),(1339,5),(1341,6),(1342,7)):
    segment='hw=hw.concat' if i>5 else None
    stop="if(edoneCompute&&r%d.err)return send(res,502,{ok:false,error:r%d.err});"%(i,i)
    if segment:patch(n,segment,stop+' '+segment)
    else:
        require('const r%d=await genText'%i in lines[n-1])
        lines[n-1]+=' '+stop
require('const pk=newPackageDir(title)' in lines[1333])
lines[1342]=lines[1333]+'\n'+lines[1342]
lines[1333]=''
# Keep a submitter's quota/identity detail on their own HTTP response only.
# While model grading awaits I/O, a second submit for the same seat must not
# reserve twice. Block repeated denials in this request, including batch grade.
patch(1053,"const raw=Buffer",r"""const blocked=requestCtx.getStore()?.denied;
  if(edoneCompute&&code===502&&blocked&&obj?.ok===false){
    code=blocked.status;
    obj={...obj,error:blocked.message,quota:blocked.quota};
  }
  const raw=Buffer""")
patch(1632,"const qs=quizPaperFor(k);",r"""const submission=JSON.stringify([_room,k]);
  if(edonePending.has(submission))return send(res,409,{ok:false,error:'正在评分，请勿重复交卷'});
  edonePending.add(submission);
  try{
  const qs=quizPaperFor(k);""")
patch(1637,"via='model'; }", "via='model'; }else if(edoneCompute){via='rule-fallback';}")
patch(1639,"via:via", """via:via,reason:via==='rule-fallback'?(requestCtx.getStore()?.denied?.quota?'quota':'model'):undefined""")
line(1643,"return send(res,200",r"""  const fallback=detail.some(it=>it.via==='rule-fallback');
  const notice=fallback?(requestCtx.getStore()?.denied?.message||'算力中心未返回有效评分。')+' 部分简答题已按规则评分，请联系讲师复核。':'';
  return send(res,200,{ok:true,score:Math.round(score*10)/10,total:total,computeNotice:notice});
  }finally{edonePending.delete(submission)}""")
patch(342,"submitted:!!a", """submitted:!!a,computeNotice:(a?.detail||[]).some(it=>it.via==='rule-fallback')?
  ((a.detail||[]).some(it=>it.reason==='quota')?'算力额度或请求次数受限，':'模型未能评分，')+'部分简答题已按规则评分，请联系讲师复核。':''""")
patch(1884,"via:d.via||'rule'","via:d.via||'rule',reason:d.reason")
patch(1959,"error:rr.error||'failed'});","""error:rr.error||'failed'});
  if(requestCtx.getStore()?.denied)break;""")
patch(1962,'items.length-queue.length','items.length-scored-failed.length')
patch(381,'config:state.config||{}','config:{...(state.config||{}),model:undefined}')
patch(381,'model:{baseUrl:_mc.base','model:{managed:edoneCompute,baseUrl:_mc.base')
patch(1217,'teacher:f','teacher:f,compute:edoneCompute')
patch(1922,"if(p==='/api/admin/model'){", """if(p==='/api/admin/model'){
          if(edoneCompute){
            if(b.action!=='test')return send(res,409,{ok:false,error:'请在 EDone 算力中心管理课堂模型'});
            const result=await modelChat([{role:'user',content:'只回复两个字母：OK'}],128);
            if(result.ok&&!String(result.content||'').trim())return send(res,502,{ok:false,error:'模型未返回最终答案，请检查输出上限'});
            return send(res,result.ok?200:502,{ok:result.ok,reply:result.content,error:result.error,ms:result.ms,model:'算力中心'});
          }""")
patch(1072,'const p=u.pathname;',r"""const p=u.pathname;
  const edoneIdentity=getTeacher(req);
  if(!edoneIdentity || (p==='/mcp')!==(edoneIdentity.via==='mcp'))return send(res,401,{ok:false,error:'请从EDone Team Space 登录'});
  const feature=({'/api/admin/model':'test','/api/admin/quizgen':'quiz','/api/generate/course':'package',
  '/api/packages/ai':'outline','/api/quiz/submit':'answer','/api/admin/scoreai':'grade','/api/admin/rescore':'batch'})[p];
requestCtx.enterWith({edone:edoneIdentity,feature});
  const permitted=(name)=>(edoneIdentity.access||[]).includes(name);
  if(edoneIdentity.via==='download'&&(p!=='/api/admin/homework/zip'||req.method!=='GET'))return send(res,403,{ok:false,error:'仅限作业下载'});
  const action=({'/api/rooms/create':'room.create','/api/rooms':'room.list','/api/admin/state':'room.state',
    '/api/admin/homework/zip':'homework.download','/api/report':'report.export','/api/report.csv':'report.export',
    '/api/quiz-export.csv':'report.export','/api/admin/buzz':'buzz.start','/api/admin/quiz':'quiz.publish',
    '/api/admin/quizgen':'quiz.publish','/api/admin/scoreai':'score.adjust','/api/admin/rescore':'score.adjust',
  '/api/admin/score':'score.adjust','/api/admin/material-release':'material.put','/api/admin/cards':'card.put',
    '/api/admin/rubric':'rubric.put'})[p];
  if(action&&!permitted(action))return send(res,403,{ok:false,error:'当前账号未获此项课程权限'});
  if(p.startsWith('/auth/') || p.startsWith('/api/me/mcp-token') || p.startsWith('/api/teachers') || p.startsWith('/api/dingtalk') || p==='/teachers')return send(res,403,{ok:false,error:'请在EDone权限中心管理'});
  if(p==='/api/admin/model' && edoneIdentity.role!=='admin')return send(res,403,{ok:false,error:'仅管理员可配置课程模型'});
  if((p.startsWith('/api/packages/delete') || p==='/api/package/save') && edoneIdentity.role!=='admin')return send(res,403,{ok:false,error:'仅管理员可修改团队课件包'});
  if(req.method!=='GET' && req.method!=='HEAD' && edoneIdentity.via==='web' && req.headers.origin!=='https://courses.team.example.test')return send(res,403,{ok:false,error:'无效课程请求来源'});
""")
patch(1075,'setRoom(roomQ || cookieRoom(req) || DEFAULT_ROOM);',r"""setRoom(roomQ || cookieRoom(req) || DEFAULT_ROOM);
  if((/^\/api\/(?:admin\/|report|quiz-export|room\/|generate\/)/.test(p) && p!=='/api/admin/model') ||
     (/^\/(?:ops|grader|report|room-setup|remote|admin|room|shell)$/.test(p) && (roomQ||u.searchParams.get('code')))){
    const target=roomQ||u.searchParams.get('code')||ctxRoom();
    if(!canMcpRoom(edoneIdentity,target))return send(res,403,{ok:false,error:'仅场次负责人或管理员可操作'});
  }""")
patch(1076,'Path=/; SameSite=Lax','Path=/; Secure; SameSite=Lax')
line(1095,'let mcpTeacher=','    const mcpTeacher=edoneIdentity;')
line(1096,'process.env.MCP_TOKEN','')
patch(1607,"if(p==='/api/join')",r"""if(p==='/api/admin/poll'&&!permitted(b.action==='stop'?'poll.stop':'poll.start')) return send(res,403,{ok:false,error:'当前账号未获投票权限'});
        if(p==='/api/join')""")
patch(1661,"const fname=task+'-'","const fname=String(task).replace(/[^a-zA-Z0-9_-]/g,'_').slice(0,96)+'-'")
for n in (1482,1507,1516):
    patch(n,'toUpperCase();',"""toUpperCase();
    if(!validRoom(code)||!canMcpRoom(edoneIdentity,code))return send(res,403,{ok:false,error:'场次权限不足'});""")
# Finalize votes at stop. Replacing or clearing a finished poll must not recount it.
patch(227,'if(!p.question','if(p.edoneArchived||!p.question')
patch(230,'h.polls.push(item);','p.edoneArchived=item.id; h.polls.push(item);')
for n in (589,637,1915):
    patch(n,'state.poll.active=false;',"""state.poll.active=false; archivePoll('stopped');""")
patch(594,'state.poll=',"archivePoll('replaced'); state.poll=")
# Treat student-supplied strings as text in both spreadsheet exports.
patch(225,'function pollTotal()',r"""function edoneCsv(v){
  let s=String(v==null?'':v);
  if(/^[\s\uFEFF]*[=+\-@\uFF1D\uFF0B\uFF0D\uFF20]|^[\t\r\n]/u.test(s))s="'"+s;
  return /[",\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;
}
function pollTotal()""")
line(1584,'rows.push(cells.map',"            rows.push(cells.map(edoneCsv).join(','));")
patch(1593,"subs].join(',')","subs].map(edoneCsv).join(',')")
line(1594,'text/csv',r"""          return send(res,200,'\ufeff'+lines.join('\r\n'),'text/csv; charset=utf-8','attachment; filename="class-report-'+ctxRoom()+'.csv"');""")
patch(1072,"'/api/report':'report.export'","'/report':'report.export','/api/report':'report.export'")
patch(1980,"server.listen(PORT,'0.0.0.0'","server.listen(PORT,'127.0.0.1'")
# Bind each seat to the enterprise account within this room; do not expose its id
# in the student view, exports, or teacher's list of submissions.
patch(1075,'setRoom(roomQ || cookieRoom(req) || DEFAULT_ROOM);',r"""
  if(roomQ && !validRoom(roomQ))return send(res,400,{ok:false,error:'场次编号无效'});
  setRoom(roomQ || cookieRoom(req) || DEFAULT_ROOM);
  const seat=crypto.createHmac('sha256',SESSION_SECRET).update('room:'+ctxRoom()+':'+edoneIdentity.id).digest('hex');
  function edoneEnroll(n,t){
    const name=String(n||'').trim(),tail=String(t||'').trim(),k=keyOf(name,tail);
    if(!validRoom(ctxRoom())||!fs.existsSync(roomMetaFile(ctxRoom()))||!name||name.length>64||
       /[|\x00-\x1f]/.test(name)||!/^\d{4}$/.test(tail)){
      send(res,400,{ok:false,error:'请从当前场次进入，并核对姓名及四位尾号'}); return false;
    }
    const seats=state.edoneLearners||(state.edoneLearners={});
    if(seats[k]===seat)return true;
    if(seats[k]||(!canMcpRoom(edoneIdentity,ctxRoom()) && Object.values(seats).includes(seat))){
      send(res,403,{ok:false,error:'此场次的账号与学员信息不匹配，请联系讲师核对'});return false;
    }
    seats[k]=seat;save();return true;
  }
  function edoneMaterial(){
    if(req.method!=='GET'||p!=='/api/room/file'||!roomQ||u.searchParams.get('download')!=='1')return false;
    if(state.config.materialOpen!==true||!Object.values(state.edoneLearners||{}).includes(seat))return false;
    const file=u.searchParams.get('name');
    return (cachedRoomMeta(ctxRoom()).files||[]).some(f=>f.stored===file&&f.released===true);
  }
  if(p==='/api/file'&&(!canMcpRoom(edoneIdentity,ctxRoom()) || !permitted('homework.download')))
    return send(res,403,{ok:false,error:'无权读取作业文件'});
""")
patch(1075,'if(!canMcpRoom(edoneIdentity,target))',"if(!edoneMaterial()&&!canMcpRoom(edoneIdentity,target))")
patch(1551,'ensureStudent(name,tail);','if(!edoneEnroll(name,tail))return;ensureStudent(name,tail);')
patch(1607,"if(p==='/api/join')",r"""
        if(['/api/upload','/api/homework'].includes(p) && state.config.hwOpen!==true)
          return send(res,403,{ok:false,error:'作业提交已关闭'});
        if(['/api/join','/api/draw','/api/vote','/api/quiz/submit','/api/homework','/api/buzz'].includes(p) && !edoneEnroll(b.name,b.tail))return;
        if(p==='/api/join')""")
patch(1654,'const k=','if(!edoneEnroll(name,tail))return; const k=')
patch(1661,"+'-'+Date.now()","+'-'+crypto.randomBytes(8).toString('hex')+'-'+Date.now()")
patch(1662,"const key=",r"""if(state.config.hwOpen!==true||state.edoneLearners?.[k]!==seat){
            fs.unlinkSync(path.join(dir,fname));return send(res,403,{ok:false,error:'提交窗口或学员状态已变更'});
          }
          const key=""")
patch(1773,'state.students={};','state.students={};state.edoneLearners={};')
patch(1781,'delete state.students[oldKey];','if(state.edoneLearners)delete state.edoneLearners[oldKey];delete state.students[oldKey];')
patch(1786,'delete state.students[oldKey];',r"""
            if(!nn || /[|\x00-\x1f]/.test(nn)||!/^\d{4}$/.test(nt)||nn.length>64||
               (nk!==oldKey&&(state.students[nk]||Object.keys(state.submissions).some(x=>x.startsWith(oldKey+'||')))))
              return send(res,409,{ok:false,error:'学员身份无效、已存在或已有作业，请保留姓名与尾号，仅调整分组'});
            if(nk!==oldKey&&state.edoneLearners?.[oldKey]){
              state.edoneLearners[nk]=state.edoneLearners[oldKey];delete state.edoneLearners[oldKey];
            }
            delete state.students[oldKey];""")
patch(338,'var out=[];', 'if(!state.config.materialOpen)return []; var out=[];')
patch(338,'f.released!==false','f.released===true')
patch(660,"at:new Date()", "released:false,at:new Date()")
patch(1249,"released:!b.material","released:false")
patch(1276,"if(!name||",r"if(!name||name.includes('\\')||name.includes('\0')||")
patch(1281,"const disp=String(u.searchParams.get('filename')||name)","const disp=String((cachedRoomMeta(ctxRoom()).files||[]).find(f=>f.stored===name)?.name||name)")
line(1046,"hdr['Content-Security-Policy']",r"""  hdr['X-Content-Type-Options']='nosniff';
  if(/^text\/html/i.test(hdr['Content-Type'])&&!attachment)hdr['Content-Security-Policy']="sandbox allow-scripts allow-downloads; default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'";""")
line(1539,'decodeURIComponent',r"""    let name;try{name=decodeURIComponent(p.slice('/materials/'.length))}catch{return send(res,400,'bad name','text/plain')}
    if(!name || /[\\/\x00]/.test(name) || name==='.' || name==='..')return send(res,404,'not found','text/plain');""")
body='\n'.join(lines)
body=body.replace("if(!abs.startsWith(ROOT))","if(!abs.startsWith(ROOT+path.sep) || !/\\.(?:html|css|js|png|jpe?g|webp|gif|svg|json|woff2?|ttf|pdf|mp4|mp3|ico|txt)$/i.test(abs) || /[\\\\/]data[\\\\/]/.test(abs))")
body=body.replace("!file.startsWith(path.resolve(PACKAGES_DIR,id))","!file.startsWith(path.resolve(PACKAGES_DIR,id)+path.sep)")
server.write_text(body+'\n',encoding='utf8')
lines=home.read_text(encoding='utf8').splitlines()
patch(40,'/>','/><link rel="stylesheet" href="/edone.css" />')
patch(42,'弈策课程运营系统 · YSCOT','<a href="https://work.team.example.test/sso/login" class="ed-link"><img src="/edone.svg" alt="" />EDone Team Space</a><span> /　课程运营</span>')
patch(42,'>退出</a>','>账号设置</a>')
line(44,'工作台','  <h1>课程运营</h1><p class="ed-tip">管理授课场次、教学内容和课堂互动。</p>')
patch(47,'模型与MCP','接入设置')
line(57,'模型与MCP','    <div class="card"><div class="k">课堂模型</div>')
line(58,'模型用于','      <p id="modelGuide" class="small muted">课程生成、作业评分和主观题评分使用此处设置的模型。</p>')
line(49,'tabTeachers','    <a class="tab" href="https://mcp.team.example.test/sso/login" style="text-decoration:none">权限与令牌 ↗</a>')
line(65,'MCP','      <div class="k">EDone Team Space · 统一接入</div>')
line(66,'Agent','      <p class="small muted">在 MCP 管理后台选择课程工具。每位讲师使用自己的令牌管理场次。</p>')
for i in range(67,73):lines[i-1]=''
line(73,'接入说明','      <a class="btn" href="https://mcp.team.example.test/sso/login">管理个人 MCP 令牌 ↗</a>')
line(78,'筛选场次','    <div class="card"><div class="k">筛选场次</div>')
patch(81,'id="fDate"','id="fDate" aria-label="按日期筛选"')
patch(85,'+ 新建场次','＋ 新建场次')
for i in range(91,97):lines[i-1]=''
patch(105,",'teachers'",'')
patch(109,"querySelectorAll('.tab')","querySelectorAll('.tab[data-t]')")
patch(113,"'超级管理员':(ME.role||'讲师')","'管理员':'讲师'")
line(114,'meInfo',"""    $('meInfo').textContent=ME.name+' · '+(ME.role==='admin'?'管理员':'讲师')+' · 钉钉企业账号';
    if(d.compute){
      ME.edoneCompute=true;
      document.querySelectorAll('#pane-model .card:first-child .row').forEach(function(row){row.hidden=true;row.style.display='none'});
      const guide=$('modelGuide');
      guide.textContent='课程生成与 AI 评分由 EDone 算力中心提供，按当前账号及课堂额度使用。简答题在模型不可用时按规则评分。';
      const link=document.createElement('a');
      link.href='https://work.team.example.test/sso/login?next=%2Fcompute';link.target='_top';link.className='btn';
      link.textContent='打开算力中心';guide.after(link);
      if(ME.role==='admin'){
        $('mTest').textContent='测试课堂调用（消耗 1 次）';
        link.after($('mTest'),$('mMsg'));
      }
    }else if(ME.role!=='admin')document.querySelector('#pane-model .card').hidden=true;
    if(!(ME.access||[]).includes('room.create'))$('newRoom').hidden=true;""")
patch(159,'没有符合条件的场次','没有符合条件的场次，请核对筛选条件或新建场次。')
patch(191,'loadCityData().then(openCreateRoom)','loadCityData().then(function(){ if(CITY_DATA.length)openCreateRoom();else GTSC.alert("城市列表暂不可用，请刷新后重试"); })')
for i in range(241,268):lines[i-1]=''
for i in range(115,124):lines[i-1]=''
for i in range(270,288):lines[i-1]=''
patch(288,"loadModel(); loadRooms(); loadMcpToken(); if(ME&&ME.role==='admin')loadTeachers();","if(ME.role==='admin')loadModel(); loadRooms();")
patch(288,",'teachers'",'')
patch(288,"if(ME.role==='admin')loadModel()","if(!ME.edoneCompute&&ME.role==='admin'&&(ME.access||[]).includes('room.state'))loadModel()")
body='\n'.join(lines).replace('弈策课程运营系统','EDone Team Space · 课程运营')
body=body.replace('/auth/logout','https://work.team.example.test/sso/login?next=/%3Faccount%3D1')
home.write_text(body+'\n',encoding='utf8')
lines=(root/'room.html').read_text(encoding='utf8').splitlines()
patch(33,'YSCOT · 场次入口','EDone Team Space · 场次入口')
patch(36,'把这个页面投屏或发给助教，所有入口和学员二维码都在这里。','学员扫码后需使用本团队账号登录。仅向学员分享交互端链接。')
line(88,"fetch('/api/me'",r"""fetch('/api/me',{cache:'no-store'}).then(r=>r.json()).then(d=>{
  const t=d.teacher;
  if (!t)return;
  document.getElementById('who').textContent='当前讲师　'+t.name;
  if ((t.access||[]).includes('report.export')&&/^[A-Z0-9]{4,12}$/.test(CODE)){
    const link=document.createElement('a');
    link.href='/report?room='+encodeURIComponent(CODE);
    link.textContent='课堂报告';
    link.id='edReport';
    document.getElementById('lnkOps').after(' · ',link);
  }
}).catch(()=>{});""")
(root/'room.html').write_text('\n'.join(lines)+'\n',encoding='utf8')
lines=(root/'report.html').read_text(encoding='utf8').splitlines()
line(20,'课堂报告','<div class="top" style="display:flex;justify-content:space-between;margin-bottom:14px"><div class="small muted">EDone Team Space · 课堂报告</div><div><a id="entry" href="/home">返回场次</a> · <a href="/home">场次列表</a></div></div>')
patch(29,'var _qc=',"""if(ROOM)document.getElementById('entry').href='/room?code='+encodeURIComponent(ROOM);
var _qc=""")
patch(33,'下载 CSV','下载学员 CSV')
(root/'report.html').write_text('\n'.join(lines)+'\n',encoding='utf8')
# Keep all links, downloads and score submissions in the explicitly selected room.
def write_page(rel):
    s='\n'.join(lines)+'\n'
    for code in re.findall(r'<script>(.*?)</script>',s,flags=re.S):
        subprocess.run(["node","--check"],input=code.encode(),check=True)
    (root/rel).write_text(s,encoding='utf8')
lines=(root/'course/admin.html').read_text(encoding='utf8').splitlines()
patch(253,"if(!r.ok) throw new Error('HTTP '+r.status);", """if(!r.ok){var msg=await r.json().catch(function(){return {}});throw new Error(msg.error||('HTTP '+r.status))}""")
patch(431,"document.getElementById('quizGenMsg').textContent=''","document.getElementById('quizGenMsg').textContent=e.message||'生成失败'")
patch(548,"it.via==='model'?'模型':'规则'", "it.via==='model'?'模型':it.via==='rule-fallback'?(it.reason==='quota'?'规则（算力受限，请复核）':'规则（模型未返回有效评分，请复核）'):'规则'")
for n in (570,574):
    patch(n,"local?'grader?embed=1':'grader.html?embed=1'","'/grader?embed=1&room='+encodeURIComponent(ROOM)")
patch(682,'f.released!==false','f.released===true')
write_page('course/admin.html')
lines=(root/'course/grader.html').read_text(encoding='utf8').splitlines()
patch(107,"var API=",r"""var ED_ROOM=(new URLSearchParams(location.search).get('room')||'').toUpperCase();
function edRoomPath(p){return p+(p.indexOf('?')<0?'?':'&')+'room='+encodeURIComponent(ED_ROOM)}
var API=""")
patch(129,"API+'/api/admin/homework/zip'","API+edRoomPath('/api/admin/homework/zip')")
patch(218,"fetch(API+p","fetch(API+edRoomPath(p)")
line(219,'async function post(',r"""async function post(p,b){return api(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})}""")
patch(276,"encodeURIComponent(s.key)","encodeURIComponent(s.studentKey)+'&room='+encodeURIComponent(ED_ROOM)")
for n in (296,332):
    patch(n,"fetch(API+'","fetch(API+edRoomPath('")
    patch(n,"',{method:","'),{method:")
# The submissions table is recreated after the matrix. Delegate clicks to both;
# use a student key for its detail panel and a submission key for writes.
line(249,'[data-open]','')
patch(264,'function openSubmission(key){',r"""function openSubmission(key){
  key=String(key).split('||')[0];""")
patch(296,'key:curKey','key:curKey+"||"+id')
patch(357,"async function(e){",r"""async function(e){
  var opener=e.target.closest('[data-open]');
  if(opener){e.preventDefault();openSubmission(opener.getAttribute('data-open'));$('detailCard').scrollIntoView({block:'start'});return}""")
patch(365,"isNaN(v)", "!inp.value.trim()||!Number.isFinite(v)")
patch(354,'String(x).replace',r"""String(x).replace(/^(?=[\s\uFEFF]*[=+\-@\uFF1D\uFF0B\uFF0D\uFF20]|[\t\r\n])/u,"'").replace""")
patch(355,"'fenglin-scores.csv'","'scores-'+ED_ROOM+'.csv'")
write_page('course/grader.html')
lines=(root/'live.html').read_text(encoding='utf8').splitlines()
patch(4,'AI 超级个体创造营','EDone Team Space')
patch(85,'弈策AI研究院 × 弈策课程运营系统','EDone Team Space · 课程运营')
patch(87,'AI 超级个体创造营','学员互动')
patch(152,'课程当天 09:00–17:40 · 弈策AI研究院培训室','请按讲师公布的时间与地点参加课程')
patch(162,"'camp_live_v3'","'edone_class_v1_'+ROOM")
line(233,'localStorage','')
line(234,'/api/join',r"""  try{
    var result=await fetch(API+'/api/join',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(me)});
    if(!result.ok){alert((await result.json()).error||'无法进入该场次');return}
  }catch(e){alert('课堂连接失败，请重试');return}
  try{localStorage.setItem(KEY,JSON.stringify(me))}catch(e){}""")
patch(238,"if(!r.ok)throw 0;",r"""if(r.status===403||r.status===400){try{localStorage.removeItem(KEY)}catch(_){}location.reload();return null}if(!r.ok)throw 0;""")
# Show only structured task fields, never insert a teacher's HTML in a learner's session.
for n in range(248,254):lines[n-1]=''
line(248,'',r"""    qa.replaceChildren();
    (stateData&&stateData.tasks||[]).forEach(function(t,i){
      var info=document.createElement('details'),head=document.createElement('summary'),desc=document.createElement('p');
      head.textContent=(i+1)+' 号作业 · '+t.title;
      desc.textContent=[t.scenario].concat(t.requirements||[],t.deliverable,t.acceptance).filter(Boolean).join(' · ');
      info.append(head,desc);qa.appendChild(info);
    });""")
line(269,'var ok=',"    var files=s?(Array.isArray(s.files)?s.files.length:Number(s.files)||0):0,ok=files>0;")
line(272,'var stat=',"    var stat=p?('待提交 '+p+' 个'):(ok?('已上传 '+files+' 个'+sc):'未上传');")
line(382,'matCount',r"""    if(mshow){
      $('matCount').textContent=stateData.materials.length+' 份';$('matList').replaceChildren();
      stateData.materials.forEach(function(f){
        var u;try{u=new URL(f.url,location.origin)}catch(e){return}
        var row=document.createElement('div'),a=document.createElement('a');row.style.padding='4px 0';
        if(u.origin===location.origin && (u.pathname==='/api/room/file'||u.pathname.startsWith('/materials/'))){
          a.href=u.pathname+u.search;a.download=f.name;
        }else if(u.protocol==='https:'){a.href=u.href;a.target='_blank';a.rel='noopener noreferrer'}else return;
        a.textContent=f.name;row.appendChild(a);$('matList').appendChild(row);
      });
    }""")
patch(311,"+d.total+' 分'",r"""+d.total+' 分'+(d.computeNotice?'\n'+d.computeNotice:'')""")
patch(396,"'以上是你的最终得分，记录已保存在课程系统里。'","qz.computeNotice||'以上是你的最终得分，记录已保存在课程系统里。'")
patch(425,"'答卷已提交，等待讲师汇总。'","(qz.computeNotice||'答卷已提交，等待讲师汇总。')")
write_page('live.html')
source=Path(__file__).resolve().parent
(root/'edone.css').write_bytes((source/'course-home.css').read_bytes())
(root/'edone.svg').write_bytes((source.parent/'web/public/brand/mark.svg').read_bytes())
subprocess.run(["node","--check",str(server)],check=True)
for script in re.findall(r'<script>(.*?)</script>',body,flags=re.S):
    subprocess.run(["node","--check"],input=script,text=True,check=True)
print('YSCOT 84989be prepared')
