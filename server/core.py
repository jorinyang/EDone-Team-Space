"""EDone domain primitives and the one point of dispatch for HTTP, MCP and loops."""
from __future__ import annotations
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal, get_type_hints
import contextlib, hashlib, inspect, json, logging, os, re, secrets, sqlite3, time
from pydantic import ConfigDict, Field, ValidationError, create_model, BaseModel, StringConstraints, AfterValidator

BASE=Path(__file__).resolve().parent
ROOT=Path(os.getenv("EDONE_ROOT","/srv/edone"))
STATE=ROOT/"state"
KNOWLEDGE=ROOT/"knowledge"
EVIDENCE=ROOT/"evidence"
BIN=Path(os.getenv("EDONE_BIN","/opt/edone/bin"))
FRONTEND=Path(os.getenv("EDONE_FRONTEND",str(BASE.parent/"web"/"dist")))
TOOLS={}
ROLES=("member","editor","admin")
log=logging.getLogger("edone")

def now():return int(time.time())
def key(prefix=""):return prefix+secrets.token_hex(10)
def digest(body):
    if isinstance(body,str):body=body.encode()
    return hashlib.sha256(body).hexdigest()
def dump(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False,sort_keys=True)
def parsed(text,default=None):return json.loads(text) if text else default
def rows(db,sql,args=()):return [dict(r) for r in db.execute(sql,args)]
def one(db,sql,args=()):
    r=db.execute(sql,args).fetchone()
    return dict(r) if r else None
def scalar(db,sql,args=()):
    r=db.execute(sql,args).fetchone()
    return r[0] if r else None
def insert(db,table,row):
    db.execute('INSERT INTO '+table+' ('+','.join(row)+') VALUES ('+','.join('?' for _ in row)+')',tuple(row.values()))
def update(db,table,id,values):
    db.execute('UPDATE '+table+' SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),id))

class Problem(Exception):
    def __init__(self,status,detail):
        super().__init__(detail);self.status=status;self.detail=detail
def require(rule,detail="没有访问权限",code=403):
    if not rule:raise Problem(code,detail)
def found(v,message="未找到记录，或该记录已不可见"):
    require(v is not None,message,404)
    return v
def check_version(record,version):
    require(record['revision']==version,"内容已有更新，请刷新后再提交",409)
def flat(s,limit):
    return re.sub(r'[\x00-\x1f]+',' ',s).strip()[:limit]
def atomic(path,body):
    """Materialize exclusively within an application-owned directory."""
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    tmp=path.with_name('.'+key()+'.writing')
    try:
        with tmp.open('xb') as dest:
            dest.write(body);dest.flush();os.fsync(dest.fileno())
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def init():
    for d in (STATE, STATE/"handoffs",STATE/"skills",STATE/"memory"):
        d.mkdir(mode=0o700,parents=True,exist_ok=True)
    with connection() as db:
        db.executescript((BASE/"schema.sql").read_text(encoding="utf8"))
        from .projects import initial_versions
        from .compute_budget import migrate_cny
        with transaction(db):
            migrate_cny(db)
            initial_versions(db)

@contextlib.contextmanager
def connection():
    db=sqlite3.connect((STATE/"edone.sqlite").resolve().as_uri()+"?mode=rwc",uri=True,isolation_level=None,timeout=15)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=15000")
    if (KNOWLEDGE/"catalog.sqlite").exists():
        db.execute("ATTACH DATABASE ? AS kb",((KNOWLEDGE/"catalog.sqlite").resolve().as_uri()+"?mode=ro&immutable=1",))
    try:yield db
    finally:db.close()

@contextlib.contextmanager
def transaction(db):
    if db.in_transaction:yield;return
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise
def has_catalog(db):return any(x[1]=='kb' for x in db.execute('PRAGMA database_list'))

Identifier=Annotated[str,Field(pattern=r'^[A-Za-z0-9_-]{1,100}$')]
# Keep source material byte-stable across SDKs. Only labels are trimmed.
RawText=Annotated[str,StringConstraints(strip_whitespace=False)]
def reject_blank(value):
    if not value.strip():raise ValueError("请填写有效正文")
    return value
Title=Annotated[str,Field(min_length=1,max_length=140)]
Label=Annotated[str,Field(max_length=100)]
Note=Annotated[str,Field(max_length=4000)]
Query=Annotated[str,Field(max_length=180)]
Limit=Annotated[int,Field(ge=1,le=100)]
Offset=Annotated[int,Field(ge=0,le=500000)]
Revision=Annotated[int,Field(ge=1,le=1000000000)]
class Model(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True,allow_inf_nan=False)
@dataclass
class Context:
    db:sqlite3.Connection
    user:dict
    channel:str="web"
    token:str|None=None
    scopes:list|None=None
    request_id:str|None=None
    @property
    def uid(self):return self.user["id"]
    @property
    def admin(self):return self.user['role']=='admin' and self.channel=='web'
    def admin_only(self):require(self.admin,'需要管理员在网页端操作')
    def can(self,name):
        t=TOOLS.get(name)
        if not t or not self.user["active"]:return False
        if t.web_only and self.channel!="web":return False
        if self.scopes is not None and name not in self.scopes:return False
        override=scalar(self.db,"SELECT allow FROM grants WHERE uid=? AND tool=?",(self.uid,name))
        return bool(override) if override is not None else self.user['role'] in t.roles
    def need(self,name):
        require(self.can(name),"没有使用「"+name+"」的权限")
    def allowed(self):
        perms={r[0]:r[1] for r in self.db.execute('SELECT tool,allow FROM grants WHERE uid=?',(self.uid,))}
        return [t.name for t in TOOLS.values() if (self.scopes is None or t.name in self.scopes)
                and (self.channel=='web' or not t.web_only)
                and perms.get(t.name,self.user['role'] in t.roles) and self.user['active']]

@dataclass
class Tool:
    name:str
    description:str
    schema:dict
    write:bool
    roles:tuple
    handler:Any
    validator:Any
    loop:bool=False
    external:bool=False
    web_only:bool=False
    def mcp(self):
        return {"name":self.name,"description":self.description,"inputSchema":self.schema,
                "annotations":{"readOnlyHint":not self.write,"destructiveHint":self.write,
                               "openWorldHint":self.external}}
    def public(self):
        return {"name":self.name,"description":self.description,"roles":list(self.roles),
                "write":self.write,"loop":self.loop,"web_only":self.web_only,"schema":self.schema}
def register(t):
    if t.name in TOOLS:raise ValueError(t.name)
    TOOLS[t.name]=t

def tool(name,description,write=False,roles=ROLES,loop=False,web_only=False,source_schema=False):
    def decorate(fn):
        hints=get_type_hints(fn,include_extras=True)
        fields={p.name:(hints[p.name],... if p.default is inspect.Parameter.empty else p.default)
                for p in list(inspect.signature(fn).parameters.values())[1:]}
        model=create_model(name.replace(".","_")+"_args",__base__=Model,**fields)
        schema=model.model_json_schema()
        schema.pop('title',None)
        if source_schema:
            # Web forms have server-side defaults. MCP clients must declare origin.
            for attr in ("agent","device"):
                schema["properties"][attr].pop("default",None)
                schema["properties"][attr]["minLength"]=1
                schema.setdefault("required",[]).append(attr)
            process=schema.get("$defs",{}).get("Process")
            if process:
                for attr in ("output_count","milestone_count"):
                    field=process["properties"][attr]
                    field.pop("default",None)
                    field.update(next(option for option in field.pop("anyOf") if option.get("type")=="integer"))
                    process["required"].append(attr)
        def validator(raw):
            try:
                obj=model.model_validate(raw,strict=True)
                return {k:getattr(obj,k) for k in fields}
            except ValidationError as e:
                err=e.errors(include_input=False)[0]
                raise Problem(422,'参数不符合要求 · '+'.'.join(map(str,err['loc']))+' · '+err['msg'][:110]) from None
        register(Tool(name,description,schema,write,tuple(roles),fn,validator,loop,web_only=web_only))
        return fn
    return decorate

def audit(c,name,status="ok",target="",duration=0):
    insert(c.db,"audit",dict(uid=c.uid,actor=c.user['name'],channel=c.channel,token=c.token,
                              action=flat(name,100),result=status,target=flat(str(target),110),time=now(),duration=duration))
def target_id(args,result=None):
    for src in (result,args):
        if isinstance(src,dict):
            for k in ('id','session_id','project_id','skill_id','workflow_id','target','uri'):
                v=src.get(k)
                if isinstance(v,str) and re.fullmatch('[a-zA-Z0-9_-]{1,100}',v):return v
    return ''

def dispatch(c:Context,name:str,args:dict,request_id=None):
    """Check live permissions at execution, including when replaying an idempotent write."""
    t=TOOLS.get(name)
    require(t is not None,'未知工具',404)
    start=time.monotonic()
    try:
        require(isinstance(args,dict),'参数需要是 JSON 对象',422)
        c.need(name)
        if c.channel=="loop":require(t.loop,"该工具不允许由工作流执行")
        values=t.validator(args)
        req=request_id if t.write else None
        if req is not None:
            require(isinstance(req,str) and re.fullmatch(r'[a-zA-Z0-9._-]{8,100}',req),"请求编号格式错误",422)
        with transaction(c.db) if t.write else contextlib.nullcontext():
            if t.write:
                token_hash=c.user.get("token_hash")
                user=found(one(c.db,'SELECT * FROM users WHERE id=? AND active=1',(c.uid,)))
                c.user=user;c.need(name)
                if c.token:
                    active=scalar(c.db,"SELECT digest FROM tokens WHERE id=? AND uid=? AND revoked IS NULL AND expires>?",(c.token,c.uid,now()))
                    require(active and (not token_hash or token_hash==active),"令牌已失效",401)
                    if token_hash:c.user["token_hash"]=token_hash
            if req:
                h=digest(dump(args))
                prev=one(c.db,"SELECT * FROM dedup WHERE uid=? AND action=? AND req=? AND expires>?",(c.uid,name,req,now()))
                if prev:
                    require(h==prev['digest'],"同一请求编号对应了不同参数",409)
                    audit(c,name,"replay")
                    return parsed(prev['result'])
            result=t.handler(c,**values)
            if req:
                encoded=dump(result)
                require(len(encoded)<1000000,"写入返回值过大",422)
                c.db.execute('INSERT OR REPLACE INTO dedup VALUES(?,?,?,?,?,?)',(c.uid,name,req,h,encoded,now()+86400))
            audit(c,name,"ok",target_id(args,result),int((time.monotonic()-start)*1000))
        return result
    except Problem as e:
        audit(c,name,"error:"+str(e.status),target_id(args))
        raise
    except sqlite3.IntegrityError:
        audit(c,name,"conflict",target_id(args))
        raise Problem(409,"记录存在冲突，请刷新后再试") from None
    except Exception as e:
        log.error('tool %s failed (%s)',name,type(e).__name__)
        audit(c,name,"error:500",target_id(args))
        raise Problem(500,"这次操作未能完成，请重试或查看服务日志") from None
