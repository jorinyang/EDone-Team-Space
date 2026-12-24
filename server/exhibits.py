"""Deliberately separate, inert case exhibits. Never render a catalog row to a guest."""
from __future__ import annotations
from html import escape
import hmac
from .core import *
from . import gallery,auth,handoffs

Code=Annotated[str,Field(pattern=r"^[A-Za-z0-9_-]{12,72}$")]
Paragraph=Annotated[str,Field(min_length=2,max_length=1600)]
class Manuscript(Model):
    title:Title
    category:Label
    introduction:Annotated[str,Field(min_length=2,max_length=350)]
    challenge:Paragraph
    steps:Annotated[list[Annotated[str,Field(min_length=2,max_length=250)]],Field(min_length=1,max_length=10)]
    review:Paragraph
    outcome:Paragraph
    note:gallery.Text
    palette:Literal["blue","ink","jade","iris"]="blue"

def lock_code(value,salt):
    return hashlib.pbkdf2_hmac("sha256",value.encode(),salt.encode(),600000).hex()

def locate(id):
    return "https://"+auth.HOSTS["case"]+"/show/"+id

def exhibit(c,row):
    check=not(row["revoked"] or row["expires"]<=now())
    if check:
        try:resolve(c.db,row["id"])
        except Problem:check=False
    return dict(id=row["id"],title=parsed(row["manuscript"])["title"],item=row["item"],
          url=locate(row["id"]),protected=bool(row["lock"]),created=row["created"],expires=row["expires"],
          revoked=row["revoked"],views=row["views"],seen=row["seen"],active=check,mine=row["publisher"]==c.uid)

def resolve(db,id):
    """Recheck the public grant, publisher, team pointer and upstream source every time."""
    require(re.fullmatch(r"[a-f0-9]{32}",id),"展页不可用",404)
    row=found(one(db,"SELECT * FROM case_exhibits WHERE id=? AND revoked IS NULL AND expires>?",(id,now())))
    user=found(one(db,"SELECT * FROM users WHERE id=? AND active=1",(row["publisher"],)))
    actor=Context(db,user)
    actor.need("case.exhibit");actor.need("case.read")
    current=gallery.read(actor,row["item"])
    require(gallery.active_tag(current)==row["item_tag"] and digest(row["manuscript"])==row["sha"],"展页不可用",404)
    return row

@tool("case.exhibits","核对本人发出的对外展页、有效期、访问量和撤回状态，管理员可复核团队展页。",web_only=True)
def listings(c,item:Identifier|None=None,limit:Limit=40,offset:Offset=0):
    where=""" FROM case_exhibits WHERE (publisher=? OR ?=1) AND (? IS NULL OR item=?)"""
    args=(c.uid,int(c.admin),item,item)
    items=rows(c.db,"SELECT *"+where+" ORDER BY created DESC,id LIMIT ? OFFSET ?",(*args,limit,offset))
    return dict(items=[exhibit(c,r) for r in items],total=scalar(c.db,"SELECT count(*)"+where,args))

@tool("case.exhibit","在网页复核授权依据、引用边界和脱敏展稿后，生成限时对外展页。",True,("editor","admin"),web_only=True)
def share(c,id:Identifier,item_tag:Annotated[str,Field(pattern="^[0-9a-f]{64}$")],page:Manuscript,
          authorized:bool,redacted:bool,reason:Annotated[str,Field(min_length=4,max_length=300)],
          days:Annotated[int,Field(ge=1,le=365)]=7,code:Code|None=None,public_link:bool=False):
    c.need("case.read")
    require(authorized and redacted,"请先确认材料使用授权和脱敏范围",422)
    require((code is None)==public_link,"请设置独立访问码，或明确同意持链接可读",422)
    current=gallery.read(c,id)
    tag=gallery.active_tag(current)
    require(tag==item_tag,"原案例版本有变化，请核对后再发布",409)
    content=page.model_dump()
    text="\n".join([x if type(x)==str else "\n".join(x) for x in content.values()])
    handoffs.confidential(text+"\n"+reason)
    require(not re.search(r"(?i)https?://|www\.|[a-z0-9._+-]+@[a-z0-9.-]+\.[a-z]{2,}|(?<!\d)(?:1[3-9]\d{9}|\d{17}[\dx])(?!\d)|"
                          r"(?i:(?<![a-z0-9_])(?:(?:m_|cs_|kd_|s_)[\da-f]{20}|(?:doc|skill)_[\da-f]{12,})|(?:[\w-]+\.)*"+re.escape(auth.DOMAIN)+r"\b)",text)
            and current["source_id"].casefold() not in text.casefold(),"请移除网址、个人联系方式、证件或内部资料编号",422)
    if code:require(code not in text and code not in reason,"请勿在文稿或备注中填写访问码",422)
    mid=secrets.token_hex(16)
    stamp=now()
    raw=dump(content)
    row=dict(id=mid,item=id,item_tag=tag,publisher=c.uid,reason=reason,
             manuscript=raw,sha=digest(raw),created=stamp,expires=stamp+days*86400,
             lock=lock_code(code,mid) if code else "",views=0,revoked=None,seen=None)
    insert(c.db,"case_exhibits",row)
    return exhibit(c,row)

@tool("case.unshare","撤回一个对外展页。访问码及展页链接立即失效。",True,web_only=True)
def unshare(c,id:Identifier):
    row=found(one(c.db,"SELECT * FROM case_exhibits WHERE id=?",(id,)))
    require(row["publisher"]==c.uid or c.admin)
    if not row["revoked"]:update(c.db,"case_exhibits",id,dict(revoked=now(),revoked_by=c.uid))
    return dict(id=id,revoked=True)

def export(c,id):
    c.need("case.exhibits")
    row=resolve(c.db,id)
    require(c.channel=="web" and (row["publisher"]==c.uid or c.admin))
    audit(c,"case.export",target=id)
    return render(parsed(row["manuscript"]))

def serve(request,id,code=None):
    from fastapi.responses import HTMLResponse
    headers={"Cache-Control":"private, no-store","X-Robots-Tag":"noindex, nofollow, noarchive",
             "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}
    def answer(output,status=200):return HTMLResponse(output,headers=headers,status_code=status)
    require(auth.host(request)==auth.HOSTS["case"],"展页不可用",404)
    auth.rate.use("gallery:"+auth.remote(request),120 if code is None else 135)
    if code is not None:auth.rate.use("gallery-code:"+auth.remote(request),16)
    with connection() as db:
        try:r=resolve(db,id)
        except Problem:return answer(gate("展页不可用","链接可能已撤回或过期，请联系分享人获取有效链接。",False),404)
        if r["lock"]:
            if code is None:return answer(gate("输入访问码","此案例由团队单独分享。请向分享人索取访问码。",True))
            if not re.fullmatch(r"[A-Za-z0-9_-]{12,72}",code) or not hmac.compare_digest(r["lock"],lock_code(code,id)):
                return answer(gate("访问码有误","请核对大小写并重新输入。",True),403)
        with transaction(db):
            try:r=resolve(db,id)
            except Problem:return answer(gate("展页不可用","请联系分享人获取新的链接。",False),404)
            if request.method!="HEAD":db.execute("UPDATE case_exhibits SET views=views+1,seen=? WHERE id=?",(now(),id))
        return answer(render(parsed(r["manuscript"])))

CSS="""
*{box-sizing:border-box}html{--blue:#1855d7;--ink:#101e36;--muted:#54657f;--mist:#e9f1ff;background:#f4f6fa;color:var(--ink);font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
body{margin:0;overflow-wrap:anywhere}main,header,footer{width:min(1080px,90%);margin:auto}header,footer,.line{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
header{padding:32px 0;color:var(--muted);font-size:14px}header strong{font-size:20px;color:var(--ink);letter-spacing:-.04em}
small{letter-spacing:.12em;font-size:12px;font-weight:700}article{background:white;box-shadow:0 10px 64px #1c3b6b0c;border-radius:24px;overflow:hidden}
section,.end,.gate{padding:clamp(28px,6vw,70px)}section{display:grid;grid-template-columns:22% 1fr;gap:0 5%;border-top:1px solid #e4e9f3}
section small,.gate small{color:var(--blue)}h1,h2,p,ol{margin:0}h1,h2{line-height:1.3;letter-spacing:-.035em;text-wrap:balance}
h1{font-size:clamp(34px,5vw,66px);margin:27px 0}h2{font-size:clamp(20px,2.35vw,29px);margin:8px 0 20px}
p,li{white-space:pre-line}p{font-size:clamp(16px,1.8vw,21px)}
.hero{display:block;color:white;background:linear-gradient(146deg,var(--blue),color-mix(in srgb,var(--blue) 60%,#08142e));position:relative;isolation:isolate;border:none}
.hero small{color:white}.hero p{max-width:750px;opacity:.93}.rings{position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:-1}
.rings i{position:absolute;border:1px solid #ffffff32;right:0;bottom:-12%;transform:translate(42%,42%);border-radius:50%;aspect-ratio:1}
ol{list-style:none;padding:0;counter-reset:step}li{counter-increment:step;display:grid;grid-template-columns:58px 1fr;padding:15px 0;border-bottom:1px solid #e4e9f3}
li:first-child{padding-top:0}li:last-child{border-bottom:none;padding-bottom:0}li:before{content:counter(step, decimal-leading-zero);font:700 16px/34px ui-monospace,monospace;color:var(--blue)}
.result{background:var(--mist);border:none}.result p{font-weight:600;font-size:clamp(20px,2.35vw,28px);line-height:1.6}
.end{color:var(--muted);font-size:14px;white-space:pre-line}.end strong{display:block;color:var(--ink);margin-bottom:8px}footer{padding:34px 0;font-size:13px;color:var(--muted)}
.gate{max-width:560px;margin:8vh auto}.gate h1{font-size:32px}.gate p{font-size:15px;color:var(--muted)}input,button{font:inherit;padding:12px 18px;width:100%;border:1px solid #ced8ea;border-radius:9px}input{margin-top:9px}
button{border:none;color:white;background:var(--blue);cursor:pointer;margin-top:16px;font-weight:700}button:hover{filter:brightness(.9)}
label{margin-top:26px;display:block;font-size:14px}input:focus{outline:2px solid var(--blue);outline-offset:3px}
@media(max-width:700px){section{display:block}header small{font-size:10px}header{padding:19px 0}article{border-radius:14px}li{grid-template-columns:42px 1fr}}
@media print{*{print-color-adjust:exact}article,body,html{background:white;box-shadow:none}header,footer,main{width:100%}section,.end{padding:32px}li,h2{break-inside:avoid}h2{break-after:avoid}}
"""
@lru_cache(maxsize=1)
def logo():
    # Local, release-checked brand resource only. No reference to an external host.
    from base64 import b64encode
    src=BASE.parent/"web/public/brand/mark.svg"
    if not src.is_file():return ""
    image=b64encode(src.read_bytes()).decode("ascii")
    return '<img width="22" height="27" style="vertical-align:middle;margin-right:8px" alt="" src="data:image/svg+xml;base64,'+image+'">'
def page(title,body,theme="blue",*,form=False):
    style={"ink":"--blue:#1c314d;--mist:#e8edf3","jade":"--blue:#067566;--mist:#e2f8f1",
           "iris":"--blue:#5747c2;--mist:#eeeaff"}.get(theme,"")
    # A native form POST under no-referrer sends Origin:null in Chromium.
    # Limit the document override to the passcode gate. Other pages retain no-referrer.
    meta='<meta name="referrer" content="same-origin">' if form else ''
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'+meta+
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow,noarchive"><title>'+escape(title)+' · EDone</title>'
            '<style>'+CSS+'html{'+style+'}</style></head><body>'
            '<header><strong>'+logo()+'EDone Team Space</strong><small>CASE GALLERY</small></header>'
            '<main><article>'+body+'</article></main><footer><span>EDone</span><span>案例展页</span></footer></body></html>')

def gate(title,note,enabled):
    form=('<form method="post"><label>访问码<input name="code" type="password" required minlength="12" maxlength="72" '
          'autocomplete="off" autofocus></label><button>查看案例</button></form>') if enabled else ""
    return page(title,'<div class="gate"><small>EDONE / CASE</small><h1>'+escape(title)+'</h1><p>'+escape(note)+'</p>'+form+'</div>',form=enabled)

def render(content):
    """No scripts, remote media, internal URLs or inferred fields. Also works from file://."""
    def e(k):return escape(content[k])
    rings=''.join(f'<i style="width:{i}%"></i>' for i in range(22,125,9))
    hero=('<section class="hero"><div class="rings" aria-hidden="true">'+rings+'</div><small>'+e("category")+
          '</small><h1>'+e("title")+'</h1><p>'+e("introduction")+'</p></section>')
    def block(n,label,body,end=""):
        return '<section class="'+end+'"><div><small>'+n+'</small><h2>'+label+'</h2></div>'+body+'</section>'
    return page(content["title"],hero+block("01","业务问题","<p>"+e("challenge")+"</p>")+
            block("02","如何实现","<ol>"+''.join("<li>"+escape(s)+"</li>" for s in content["steps"])+"</ol>")+
            block("03","人的判断","<p>"+e("review")+"</p>")+block("04","应用结果","<p>"+e("outcome")+"</p>","result")+
            '<div class="end"><strong>来源与适用范围</strong>'+e("note")+'</div>',content["palette"])
