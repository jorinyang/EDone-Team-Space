"""Bridge the pinned YSCOT tool list to one EDone registry, scoped to an instructor."""
import base64, hmac, httpx
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from jsonschema.validators import Draft202012Validator
from .core import *

UPSTREAM='http://127.0.0.1:8899/mcp'
HOST="courses.team.example.test"
def identity(c,via="web"):
    data=dict(id=c.uid,name=c.user['name'],role='admin' if c.user['role']=='admin' else 'teacher',
              exp=now()+30,via=via,access=[n[7:] for n in c.allowed() if n.startswith('course.')])
    raw=base64.urlsafe_b64encode(dump(data).encode()).decode().rstrip("=")
    sig=hmac.new(os.environ["EDONE_YSCOT_SECRET"].encode(),raw.encode(),"sha256").hexdigest()
    return raw+'.'+sig

def homework_ticket(c,args,record):
    # Keep the instructor's name, filters, and upstream signature out of the public URL.
    ref=key("hw_")
    insert(c.db,'homework_tickets',dict(hash=digest(ref),uid=c.uid,room=args['room'],task=args.get('task','').strip(),
           student=args.get('student','').strip(),expires=now()+900))
    return dict(record,url='https://api.team.example.test/files/homework/'+ref,
        authorization='GET with the requesting member’s EDone Bearer token',expires_in=900)

def download_homework(c,ref):
    c.need('course.homework.download')
    row=found(one(c.db,'SELECT * FROM homework_tickets WHERE hash=? AND uid=? AND expires>?',(digest(ref),c.uid,now())),
              '下载链接已过期或不属于本账号')
    client=httpx.Client(timeout=100,trust_env=False,follow_redirects=False)
    endpoint=UPSTREAM.rsplit('/',1)[0]+'/api/admin/homework/zip'
    reply=None
    def close():
        if reply is not None:reply.close()
        client.close()
    try:
        request=client.build_request('GET',endpoint,headers={'Host':HOST,'X-EDone-Teacher':identity(c,'download')},
                                      params={k:row[k] for k in ('room','task','student')})
        reply=client.send(request,stream=True)
        if reply.status_code==403:raise Problem(403,'无权下载此场次的作业')
        if reply.status_code==404:raise Problem(404,'没有可下载的作业')
        require(reply.status_code==200 and reply.headers.get('Content-Type','').startswith('application/zip'),'课程服务暂不可用',503)
        audit(c,'course.homework.file',target=row['room'])
        return StreamingResponse(reply.iter_bytes(chunk_size=131072),media_type='application/zip',
            headers={'Content-Disposition':'attachment; filename="EDone-homework-'+row['room']+'.zip"'},
            background=BackgroundTask(close))
    except httpx.HTTPError:
        close();raise Problem(503,'课程服务暂不可用') from None
    except Exception:
        close();raise

def request(c,method,params):
    try:
        res=httpx.post(UPSTREAM,headers={'x-edone-teacher':identity(c,"mcp"),
             "Host":HOST,"x-forwarded-host":HOST,"x-forwarded-proto":"https"},
             json=dict(jsonrpc="2.0",method=method,params=params,id=1),timeout=35,trust_env=False)
        if res.status_code==401:raise Problem(503,'课程服务身份桥接未完成')
        return res.raise_for_status().json()["result"]
    except (httpx.HTTPError,ValueError,KeyError):
        raise Problem(503,"课程服务暂不可用") from None

def install(spec):
    method=spec["name"]
    name="course."+method
    readonly=method in ('room.list','room.state','screen.url','report.export','homework.list','homework.download','remote.state')
    schema=spec['inputSchema'];schema['additionalProperties']=False
    if method=='homework.download':
        spec['description']='按场次、任务或学员生成作业 ZIP 下载链接。15 分钟内使用本人的授权令牌 GET 下载。'
    if method=='quiz.publish':
        schema['required']=list(dict.fromkeys([*schema.get('required',[]),'room']))
    if method=='room.create':
        schema['properties'].update({key:dict(type="string",maxLength=120) for key in ['city','date','province','project']})
        schema['required']=['title']
    for k,v in schema['properties'].items():
        if v.get('type')=='string':
            v.setdefault('maxLength',12000000 if k=='data_base64' else 20000)
            if k in ('title','question'):v['minLength']=1
        if k=='room':v['pattern']='^[A-Z0-9]{4}$'
    validator=Draft202012Validator(schema)
    def validate(args):
        err=next(validator.iter_errors(args),None)
        require(err is None,'课程参数不符合约定，请检查字段和四位场次码',422)
        return args
    def invoke(c,**args):
        data=request(c,"tools/call",dict(name=method,arguments=args))
        text='\n'.join(str(v.get('text','')) for v in data.get('content',[]))
        if data.get('isError'):
            raise Problem(403 if '无权' in text else 422,flat(text,220) if '无权' in text else "课程工具调用失败，请检查场次和参数")
        try:result=json.loads(text)
        except ValueError:result=text
        if method=='homework.download' and isinstance(result,dict) and result.get('url'):
            return homework_ticket(c,args,result)
        if isinstance(result,dict):return result
        if isinstance(result,list):return dict(items=result)
        return dict(text=result)
    register(Tool(name,"课程运营 · "+spec["description"],schema,not readonly,ROLES,invoke,validate,
                  loop=method in ('room.list','room.state','homework.list'),external=True))
for row in json.loads((BASE/'course_tools.json').read_text(encoding='utf8')):install(row)
