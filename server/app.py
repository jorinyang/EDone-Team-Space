"""Browser API, per-host SSO, downloads and a single per-person MCP interface."""
from __future__ import annotations
from contextlib import asynccontextmanager
from urllib.parse import quote,urlsplit,parse_qs
from pathlib import Path
import asyncio, mimetypes, os, json, logging
from deployment.package_bridge import assemble as bridge_zip
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse,FileResponse,HTMLResponse,PlainTextResponse
from starlette.concurrency import run_in_threadpool
from . import auth,access,protocol,projects,abilities,knowledge,minutes,handoffs,loops,courses,a2a,discovery,topics,materials
from . import exhibits,oauth,compute,scheduling
from . import contest,catering,open_source,suite_catalog
from . import collab, collab_delivery
from .core import *

async def seal_journals(stop):
    while not stop.is_set():
        try:
            await run_in_threadpool(handoffs.journal.due_files)
        except Exception:
            logging.getLogger(__name__).warning("Private journal maintenance unavailable. Will retry.")
        try:
            await asyncio.wait_for(stop.wait(), timeout=30)
        except asyncio.TimeoutError:
            pass


@asynccontextmanager
async def lifespan(app):
    init()
    stop = asyncio.Event()
    writer = asyncio.create_task(seal_journals(stop))
    try:
        yield
    finally:
        stop.set()
        await writer

app=FastAPI(title="EDone Team Space",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan,redirect_slashes=False)
app.add_exception_handler(oauth.OAuthProblem,oauth.oauth_error)
app.include_router(oauth.router)
app.include_router(compute.router)
TITLE=dict(work="团队工作台",context="上下文地图",kb="知识库",case="案例库",ability="能力共享中心",project="项目信息中心",
           courses="课程运营中心",mcp="MCP 管理后台",auth="授权中心",static="静态资源",api="API 网关")
PUBLIC_ASSET={".svg",".png",".webp",".js",".css",".woff2",".ico",".txt"}
MAX_REQUEST=26*1024*1024

@app.middleware("http")
async def guard(request:Request,next):
    try:
        hostname=auth.host(request)
        request.state.site=hostname.split('.')[0]
        p=request.url.path
        if request.method in ('POST','PUT','DELETE','PATCH'):
            size=request.headers.get('content-length','')
            if not size.isdigit():raise Problem(411,"请发送 Content-Length")
            if int(size)>MAX_REQUEST:raise Problem(413,"提交内容过大")
        if request.state.site=="static" and p!='/' and not p.startswith(('/assets/','/brand/','/sites/','/healthz','/favicon')):
            raise Problem(404,"没有这个资源")
        if p.startswith("/__") and request.headers.get("x-edone-internal")!="course-v1":raise Problem(404,'路径不可用')
        resp=await next(request)
    except Problem as e:resp=JSONResponse({"error":e.detail},status_code=e.status)
    resp.headers.setdefault('Cache-Control','no-store')
    resp.headers['X-Content-Type-Options']='nosniff'
    resp.headers['Referrer-Policy']='no-referrer'
    resp.headers['X-Frame-Options']='SAMEORIGIN'
    resp.headers['Permissions-Policy']='geolocation=(), microphone=(), camera=()'
    if resp.headers.get('content-type','').startswith('text/html'):
        resp.headers.setdefault("Content-Security-Policy","default-src 'self'; script-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")
    return resp
@app.exception_handler(compute.budget.Limit)
async def handle_limit(request,exc):
    return JSONResponse({"error":exc.detail,"quota":exc.quota},status_code=429)
@app.exception_handler(Problem)
async def handle_problem(request,exc):
    if request.url.path in ('/callback','/start','/sso/finish','/sso/login','/api/dingtalk/callback') and 'text/html' in request.headers.get('accept',''):
        from html import escape
        return HTMLResponse('<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>EDone Team Space · 登录</title>'
         '<body style="font:16px/1.8 system-ui;color:#1b3058;background:#f5f7fc;max-width:560px;margin:15vh auto;padding:28px"><b>EDone Team Space</b><h2>登录暂未完成</h2><p>'+
         escape(exc.detail)+'</p><a href="https://work.team.example.test/sso/login">重新通过钉钉登录</a></body></html>',status_code=exc.status)
    return JSONResponse({"error":exc.detail},status_code=exc.status,headers=(
        oauth.challenge(request) if exc.status==401 and request.url.path in oauth.ENDPOINTS else
        {"WWW-Authenticate":"Bearer"} if exc.status==401 and request.url.path=="/a2a" else {}))
@app.exception_handler(RequestValidationError)
async def invalid(request,exc):
    return JSONResponse({"error":"请求参数不符合要求，请检查必填项"},status_code=422)

@app.api_route("/healthz",methods=["GET","HEAD"])
def health(request:Request):
    return {"ok":True,"service":request.state.site}
@app.get("/sso/login")
def login(request:Request,next:str="/"):
    auth.rate.use('login:'+auth.remote(request),60)
    with connection() as db:return auth.launch(db,request,next)
@app.get("/start")
def start(request:Request,flow:str):
    with connection() as db:return auth.start(db,request,flow)
@app.get("/callback")
def callback(request:Request):
    auth.rate.use('callback:'+auth.remote(request),60)
    with connection() as db:return auth.callback(db,request)
@app.get('/api/dingtalk/callback')
def gate_callback(request:Request):
    require(auth.host(request)==auth.HOSTS['api'])
    from urllib.parse import urlencode
    return auth.goto(auth.CALLBACK+"?"+urlencode({k:v for k,v in request.query_params.items() if k in ('authCode','code','state','error')}))
@app.get("/sso/finish")
def finish(request:Request,ticket:str):
    with connection() as db:return auth.finish(db,request,ticket)

@app.get("/__course_access")
def course_access(request:Request):
    require(auth.host(request)==auth.HOSTS["courses"])
    with connection() as db:
        c=auth.web(db,request)
        c.need('course.room.list')
        return Response(status_code=204,headers={"X-EDone-Teacher":courses.identity(c)})
@app.get("/__course_start")
def course_start(request:Request):
    require(auth.host(request)==auth.HOSTS["courses"])
    target=request.headers.get("x-original-uri","/")
    if target.startswith('/api/'):raise Problem(401,'请从EDone工作台登录')
    with connection() as db:return auth.launch(db,request,target)
@app.get("/api/me")
def me(request:Request):
    with connection() as db:
        c=auth.web(db,request)
        return {**auth.user_info(c), 'guide':(ROOT/'guide'/'index.html').is_file()}

@app.api_route("/show/{id}",methods=["GET","HEAD","POST"])
async def public_exhibit(request:Request,id:str):
    submitted=None
    if request.method=="POST":
        require(request.headers.get("content-type","").split(";")[0]=="application/x-www-form-urlencoded"
                and int(request.headers["content-length"])<=512,"请输入访问码",400)
        origin=request.headers.get("origin")
        require(not origin or origin=="https://"+auth.HOSTS["case"],"展页来源无效")
        try:
            fields=parse_qs((await request.body()).decode("ascii"),max_num_fields=1)
            submitted=fields.get("code",[""])[0]
        except (UnicodeError,ValueError):raise Problem(400,"访问码格式错误") from None
    return await run_in_threadpool(exhibits.serve,request,id,submitted)
@app.post("/api/logout")
def logout(request:Request):
    with connection() as db:
        c=auth.web(db,request,mutate=True)
        auth.logout(c)
    r=JSONResponse({"ok":True});auth.cookie(r,auth.COOKIE,"",0)
    return r

@app.post("/api/tools/{name}")
def call_tool(request:Request,name:str,args:dict):
    with connection() as db:
        if request.headers.get("authorization") and auth.host(request)==auth.HOSTS["api"]:
            c=auth.bearer(db,request)
        else:c=auth.web(db,request,mutate=True)
        auth.rate.use('tool:'+c.uid,440)
        return dispatch(c,name,args,request.headers.get("idempotency-key"))

@app.get("/api/registry")
def registry(request:Request,summary:bool=False):
    with connection() as db:
        c=auth.web(db,request)
        allowed=set(c.allowed())
        items=[t.public() for t in sorted(TOOLS.values(),key=lambda x:x.name) if c.admin or t.name in allowed]
        if summary:
            for item in items:item.pop('schema')
        return {"items":items}
@app.get("/api/registry/{name}")
def selected_definition(request:Request,name:str):
    with connection() as db:
        c=auth.web(db,request)
        t=TOOLS.get(name)
        require(t and (c.admin or c.can(name)),"该工具未授权或不可用",403)
        if t.web_only:return {"name":name,"inputSchema":t.schema,"web_only":True}
        return discovery.details(c,t)
@app.get('/api/review/{id}')
def review_detail(request:Request,id:str):
    with connection() as db:
        return loops.review_info(auth.web(db,request),id)
@app.get('/api/tokens')
def list_tokens(request:Request,uid:str|None=None):
    with connection() as db:
        c=auth.web(db,request)
        return {"items":access.tokens(c,uid or c.uid)}
@app.post('/api/tokens')
def create_token(request:Request,data:access.TokenRequest):
    with connection() as db:
        c=auth.web(db,request,mutate=True)
        auth.rate.use("token:"+c.uid,12)
        with transaction(db):
            c.user=found(one(db,"SELECT * FROM users WHERE id=? AND active=1",(c.uid,)))
            return access.issue(c,data.label,data.scopes,data.days)
@app.post('/api/tokens/{id}/{action}')
def manage_token(request:Request,id:str,action:str):
    require(action in ("rotate","revoke"),'未知操作',404)
    with connection() as db:
        c=auth.web(db,request,mutate=True)
        return access.revoke_token(c,id,rotate=(action=="rotate"))
@app.get("/api/members")
def users(request:Request):
    with connection() as db:return {"items":access.members(auth.web(db,request))}
@app.post("/api/members")
def add_user(request:Request,data:access.Invite):
    with connection() as db:return access.add_member(auth.web(db,request,mutate=True),data)
@app.post("/api/members/{id}")
def edit_user(request:Request,id:str,data:access.SetUser):
    with connection() as db:return access.manage(auth.web(db,request,mutate=True),id,data)
@app.get("/api/audit")
def audit_log(request:Request,uid:str|None=None,before:int|None=None,limit:int=60,action:str=""):
    with connection() as db:
        c=auth.web(db,request)
        return {"items":access.history(c,uid,limit,before,action)}

@app.get('/files/{kind}/{id}')
def protected_file(request:Request,kind:str,id:str):
    with connection() as db:
        c=auth.bearer(db,request) if request.headers.get('authorization') else auth.web(db,request)
        if kind=="exhibit":
            return HTMLResponse(exhibits.export(c,id),headers={
                "Content-Disposition":'attachment; filename="EDone-Case.html"',
                "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; sandbox"})
        if kind=="calendar":
            auth.rate.use("calendar:"+c.uid,40)
            content=projects.export_month(c,id)
            audit(c,"project.calendar.export",target=id)
            return Response(content,media_type="text/calendar; charset=utf-8",
                       headers={"Content-Disposition":'attachment; filename="EDone-'+id+'.ics"'})
        if kind=='material':
            c.need("material.download")
            info=materials.download(c,id)
            audit(c,"material.download",target=id)
            return FileResponse(materials.path(id,info["sha"]),filename=info["filename"],media_type="application/octet-stream",
                                headers={"X-SHA256":info["sha"],"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})
        if kind=='homework':return courses.download_homework(c,id)
        if kind=='bridge' and id=='edone':
            require(c.channel=='web',"请在 MCP 管理页登录后下载")
            blob=bridge_zip()
            audit(c,'bridge.download')
            return Response(content=blob,media_type='application/zip',headers={'Content-Disposition':'attachment; filename="EDone-Bridge.zip"','X-SHA256':digest(blob)})
        if kind in ("kb","thumb","office"):
            c.need("kb.read" if kind=="thumb" else "kb.download")
            row=knowledge.doc_info(c,id)
            if kind=="office":
                info=knowledge.download(c,id,"docx")
                path=ROOT/'office'/(id+'.docx')
                require(digest(path.read_bytes())==info["sha256"],'Word 导出件校验未通过',503)
                audit(c,'kb.download.docx',target=id)
                return FileResponse(path,filename=info['name'],media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                                    headers={"X-SHA256":info['sha256']})
            if kind=='thumb':
                path=EVIDENCE/'thumb'/(row['sha']+'.webp')
                require(row['thumb'] and not row['restricted'] and path.is_file(),"没有预览图",404)
                return FileResponse(path,media_type='image/webp',headers={'Cache-Control':'private, max-age=120'})
            info=knowledge.download(c,id)
            path=knowledge.file_path(row)
            audit(c,'kb.download',target=id)
            return FileResponse(path,filename=info['name'],media_type='application/octet-stream',headers={"X-SHA256":row['sha']})
        if kind=='skills':
            c.need("skill.download")
            row=abilities.skill_row(c,id);data=abilities.skill_zip(row)
            audit(c,'skill.download',target=id)
            return Response(content=data,media_type="application/zip",headers={'Content-Disposition':'attachment; filename="'+row['meta']['name']+'.zip"',
                         "X-SHA256":digest(data)})
        raise Problem(404,"未找到资源")

def mcp_call(request,body):
    if auth.host(request) not in (auth.HOSTS['api'],auth.HOSTS['mcp']):raise Problem(404,"请使用统一的 MCP 地址")
    origin=request.headers.get("origin")
    require(origin is None or origin in ("https://"+auth.HOSTS["mcp"],"https://"+auth.HOSTS["api"]),"无效来源")
    auth.rate.use('rpc:'+auth.remote(request),900)
    with connection() as db:
        c=auth.bearer(db,request)
        try:msg=json.loads(body)
        except (json.JSONDecodeError,ValueError,UnicodeError,RecursionError):
            return JSONResponse(protocol.rpc_error(None,-32700,'JSON 无效'),status_code=400)
        response=protocol.handle(c,msg,request.headers.get('idempotency-key'),full=request.url.path=='/mcp/full',
                                 suite=suite_catalog.PATHS.get(request.url.path))
        return Response(status_code=202) if response is None else JSONResponse(response)
@app.post("/mcp")
@app.post("/mcp/full")
@app.post("/mcp/contest")
@app.post("/mcp/catering")
async def mcp(request:Request):
    require('application/json' in request.headers.get('content-type',''),"需要 application/json",415)
    return await run_in_threadpool(mcp_call,request,await request.body())
@app.api_route('/mcp',methods=['GET','HEAD'])
@app.api_route('/mcp/full',methods=['GET','HEAD'])
@app.api_route('/mcp/contest',methods=['GET','HEAD'])
@app.api_route('/mcp/catering',methods=['GET','HEAD'])
def mcp_get(request:Request):
    oauth.protected(request)
    with connection() as db:auth.bearer(db,request)
    # Stateless transport. GET starts no event stream after authentication.
    return Response(status_code=405,headers={"Allow":"POST"})

@app.api_route("/.well-known/agent-card.json",methods=["GET","HEAD"])
def agent_card(request:Request):
    require(auth.host(request)==auth.HOSTS['api'],"请使用 API 网关",404)
    return a2a.card()

def agent_call(request,body):
    with connection() as db:
        c=auth.bearer(db,request)
        c.channel="a2a"
        version=request.headers.get("a2a-version",request.query_params.get("A2A-Version",""))
        return JSONResponse(a2a.handle(c,body,version),headers={"A2A-Version":"1.0"})

@app.post("/a2a")
async def agent(request:Request):
    require(auth.host(request)==auth.HOSTS["api"],"请使用 API 网关",404)
    require(request.headers.get("origin") in (None,"https://"+auth.HOSTS["api"]),"无效来源")
    require(request.headers.get("content-type","").split(";")[0].strip().lower()=="application/json","需要 application/json",415)
    require(int(request.headers["content-length"])<=65536,"交接查询请求超过 64 KiB",413)
    auth.rate.use('a2a:'+auth.remote(request),900)
    return await run_in_threadpool(agent_call,request,await request.body())

def flow_policy(html):
    import base64
    code=re.findall(r'<script(?: type="module")?>(.*?)</script>',html,flags=re.S)
    policy=" ".join("'sha256-"+base64.b64encode(hashlib.sha256(v.encode()).digest()).decode()+"'" for v in code)
    return ("default-src 'none'; img-src 'self' data: blob:; style-src 'unsafe-inline'; "
            "script-src "+(policy or "'none'")+"; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

@app.get("/compute/flows")
def compute_flows(request:Request):
    """The published, self-contained diagram is independent of any private manual."""
    require(request.state.site=='work','请从工作台打开算力中心',404)
    with connection() as db:
        if not auth.web(db,request,required=False):
            return auth.goto('/sso/login?next='+quote('/compute/flows#compute',safe=""))
    page=BASE.parent/'docs'/'flows.html'
    require(page.is_file(),"协作流程图尚未生成",404)
    html=page.read_text(encoding='utf8')
    return HTMLResponse(html,headers={'Cache-Control':'private, no-store',
        'Content-Security-Policy':flow_policy(html),'Cross-Origin-Resource-Policy':'same-origin'})

@app.api_route("/guide",methods=["GET","HEAD"])
@app.api_route("/guide/{asset:path}",methods=["GET","HEAD"])
def guide(request:Request,asset:str=""):
    require(request.state.site=='work','请从工作台打开操作手册',404)
    if request.url.path=='/guide':return auth.goto('/guide/')
    name=asset or "index.html"
    valid=r"(?:index\.html|flows\.html|guide\.(?:css|js)|chapters\.js|media/[0-9]{2}-[a-z0-9-]{1,46}\.(?:mp4|webp|vtt)|EDone-Guide\.zip)"
    require(re.fullmatch(valid,name),"没有此手册资源",404)
    with connection() as db:
        if name.endswith('.html'):
            if not auth.web(db,request,required=False):
                return auth.goto('/sso/login?next='+quote(request.url.path,safe=""))
        else:auth.web(db,request)
    root=(ROOT/"guide").resolve()
    target=(root/name).resolve()
    require(target.is_relative_to(root) and target.is_file(),"手册资源尚未就绪",404)
    headers={"Cache-Control":"private, no-store","Cross-Origin-Resource-Policy":"same-origin"}
    if name=="flows.html":
        headers["Content-Security-Policy"]=flow_policy(target.read_text(encoding='utf8'))
    types={'.vtt':'text/vtt','.js':'text/javascript','.mp4':'video/mp4','.webp':'image/webp'}
    return FileResponse(target,filename=name if name.endswith('.zip') else None,media_type=types.get(target.suffix),headers=headers)

@app.get('/api/status')
def app_health(request:Request):
    with connection() as db:
        c=auth.web(db,request)
        c.admin_only()
        return dict(tools=len(TOOLS),remote_tools=sum(not t.web_only for t in TOOLS.values()),
            courses=len([t for t in TOOLS if t.startswith("course.")]),
            knowledge=parsed(scalar(db,"SELECT v FROM kb.build WHERE k='stats'")) if has_catalog(db) else {},
            ingest=parsed((ROOT/'ingestion.json').read_text()) if (ROOT/'ingestion.json').is_file() else {},
            service=parsed(scalar(db,"SELECT val FROM markers WHERE name='worker'"),{}),
            index=parsed(scalar(db,"SELECT val FROM markers WHERE name='index-health'"),{}),
            indexing=scalar(db,"SELECT val FROM markers WHERE name='minute-indexed'")!=(scalar(db,"SELECT val FROM markers WHERE name='minute-generation'") or '0'),
            queue=scalar(db,"SELECT count(*) FROM index_queue"))
@app.api_route("/{path:path}",methods=["GET","HEAD"])
def site(request:Request,path:str):
    name=request.state.site
    if name=="auth" and not path:return auth.goto('https://work.team.example.test/sso/login')
    if name=="api" and not path:return {"service":"EDone Team Space API","auth":"DingTalk / MCP OAuth / Bearer","mcp":"https://mcp.team.example.test/mcp","agentCard":"https://api.team.example.test/.well-known/agent-card.json"}
    if name=="static" and not path:return {"service":"EDone Team Space Static","status":"ready"}
    if path.startswith(("assets/","brand/","favicon")):
        file=(FRONTEND/path).resolve()
        require(file.is_relative_to(FRONTEND.resolve()) and file.suffix.lower() in PUBLIC_ASSET and file.is_file(),"资源不存在",404)
        from . import web_assets
        return web_assets.serve(file,request,path)
    require(auth.host(request) in auth.WEB_HOSTS and not path.startswith(("api/","sso/","files/","__",".")),"没有这个页面",404)
    page=FRONTEND/"index.html"
    require(page.is_file(),"部署中，请稍后访问",503)
    text=page.read_text(encoding='utf8').replace('<title>EDone Team Space</title>','<title>'+TITLE[name]+' · EDone Team Space</title>')
    if name=='work' and path.rstrip('/')=='compute':
        text=text.replace('<title>'+TITLE[name]+' · EDone Team Space</title>','<title>算力中心 · EDone Team Space</title>')
    from . import web_assets
    text=text.replace('</head>',web_assets.hints(FRONTEND,name,path,request.query_params)+'</head>')
    return HTMLResponse(text)
