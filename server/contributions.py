"""Member contributions. An unconfirmed file is never a searchable document."""
from __future__ import annotations
import base64, binascii
from .core import *
from . import auth, document_text
from . import handoffs as h, materials

DETAIL="https://"+auth.HOSTS["kb"]+"/?doc="

class Details(Model):
    title:Title
    source:Title
    category:Literal["案例","课程","方法论"]
    project:Label=""
    version:Title
    audience:Label=""
    course:Label=""
    exercise:Literal["","理论题","实训题","混合题"]=""
    material:Literal["实际使用","练习样稿","AI 生成","待核实"]="待核实"
    answers:Literal["含答案","无答案","另存","待核实"]="待核实"
    rubric:Literal["含评分标准","无评分标准","另存","待核实"]="待核实"
    license:Literal["允许团队复用","仅供查阅","待核实"]="待核实"
    description:Note=""

def original(id,sha):
    require(re.fullmatch('kd_[0-9a-f]{20}',id) and re.fullmatch('[0-9a-f]{64}',sha),'原件标识异常',500)
    return STATE/'contributions'/id/sha

def _suggest(filename,excerpt):
    name=Path(filename).stem[:140]
    text=name+' '+excerpt[:250]
    kind='实训题' if re.search('实操|实训|实战题|实作题',text) else '理论题' if re.search('考题|试卷|考试|试题|题库',text) else ''
    category='课程' if kind or re.search('讲义|课件|培训|课程|学员|备课|工作坊',text) else (
             '案例' if re.search('客户|项目|案例|大赛|陪跑|交付|复盘|作品|执行清单',text) else '方法论')
    version=re.search(r'(?i)(?:v\d+(?:\.\d+){0,4}|第.{1,5}版|交付版|终稿|修订版)',name)
    project=re.search(r'(?:项目名称|所属项目|项目)[：:]\s*([^，。；;\n]{2,60})',text)
    return Details(title=name,source=filename,category=category,exercise=kind,project=project[1].strip() if project else "",
                   version=version[0] if version else '初版').model_dump()

VISIBLE=""" FROM kb_contributions k JOIN users u ON u.id=k.owner AND u.active=1
 WHERE (k.stage='team' OR (k.stage='private' AND k.owner=?)) """
SELECT='SELECT k.*,u.name author'+VISIBLE

def _to_doc(c,r):
    m=parsed(r['meta'])
    ext=Path(r['filename']).suffix[1:].lower()
    detail=DETAIL+r["id"]
    path=" / ".join(x for x in (m["category"],m.get("project"),m.get("course"),m.get("exercise"),m["version"],m["source"]) if x)
    result=dict(id=r["id"],name=m["title"],path=path,format=ext,original_format=ext,sha=r["sha"],
                category=m['category'],teacher=r["author"],updated=r["updated"],source=detail,
                thumb=0,restricted=int(r["stage"]=="private"),quality='可检索正文' if r["sections"] else '仅元数据',
                excerpt=r['excerpt'],sections=r['sections'],chars=r['chars'],size=r['size'],duplicate=0,
                origin='contribution',original_name=r["filename"],owner_view=c.uid==r["owner"],
                scope=r["stage"],details=m,agent=r["agent"],
                reusable=r["stage"]=="team" and m.get("license")=="允许团队复用")
    if r['owner']==c.uid and r['stage']=='private':result['device']=r['device']
    return result

def lookup(c,id):
    return _to_doc(c,found(one(c.db,SELECT+' AND k.id=?',(c.uid,id))))

def listing(c,sha=None):
    if not c.can("kb.read"):return []
    return [_to_doc(c,v) for v in rows(c.db,SELECT+(' AND k.sha=?' if sha else '')+' ORDER BY k.updated DESC,k.id',
                                       (c.uid,sha) if sha else (c.uid,))]

def passage_source(row):
    if row.get("origin")=="contribution":return "kb_sections","doc",row["id"]
    return "kb.passages","sha",row['sha']

def same_sources(c,sha):
    current=listing(c,sha)
    if has_catalog(c.db):
        current+=rows(c.db,"SELECT id,name,path,category,teacher,updated FROM kb.docs WHERE sha=? AND "+
                      ("1" if c.admin else "restricted=0")+" ORDER BY updated DESC,id",(sha,))
    return [dict(id=x['id'],name=x['name'],category=x['category'],teacher=x['teacher'],path=x['path'],
                 updated=x['updated'],scope=x.get('scope','snapshot')) for x in current]

@tool("kb.prepare","上传普通文件并提取正文供本人核对，返回 upload_id 与建议字段。文件不立即入库。MCP 需提供真实设备和框架，单件上限 16 MiB。",True,source_schema=True)
def prepare(c,filename:Title,data_base64:materials.Encoded,agent:h.Framework='EDone',device:h.Device='Web'):
    c.need('kb.read')
    if c.channel=='web':agent,device='EDone','Web'
    h.submission(c,'knowledge',agent,device,None,None)
    try:data=base64.b64decode(data_base64,validate=True)
    except (ValueError,binascii.Error):raise Problem(422,'请提供完整的 Base64 文件内容') from None
    materials.check_file(filename,data)
    sha=digest(data)
    old=one(c.db,"SELECT * FROM kb_contributions WHERE owner=? AND sha=? AND filename=? AND agent=? AND device=? AND stage='pending' AND created>?",
            (c.uid,sha,filename,agent,device,now()-86400))
    if old and original(old['id'],sha).is_file():rec=old
    else:
        require(scalar(c.db,"SELECT count(*) FROM kb_contributions WHERE owner=? AND stage='pending' AND created>?",(c.uid,now()-86400))<30,
            '待确认文件过多，请先确认或丢弃已有文件',429)
        used=scalar(c.db,"SELECT coalesce(sum(size),0) FROM kb_contributions WHERE owner=?",(c.uid,))
        require(used+len(data)<=1024**3,'个人知识库原件已达 1 GiB，请联系管理员',413)
        sections=document_text.extract(data,filename)
        combined='\n'.join(v[1] for v in sections)
        for at in range(0,len(combined),16000):h.confidential(combined[max(at-256,0):at+16000])
        excerpt='\n'.join(v[1][:400] for v in sections[:4])[:400]
        id=key('kd_')
        rec=dict(id=id,owner=c.uid,sha=sha,filename=filename,size=len(data),agent=agent,device=device,
                 created=now(),updated=now(),stage='pending',meta=dump(_suggest(filename,excerpt)),
                 chars=sum(len(v[1]) for v in sections),sections=len(sections),excerpt=excerpt)
        insert(c.db,'kb_contributions',rec)
        c.db.executemany('INSERT INTO kb_sections VALUES (?,?,?,?,?,?)',
                         ((id,i,*v) for i,v in enumerate(sections,1)))
        atomic(original(id,sha),data)
    same=same_sources(c,sha) if c.can('kb.list') else []
    return dict(upload_id=rec['id'],filename=filename,size=rec['size'],suggested=parsed(rec['meta']),
                sections=rec['sections'],chars=rec['chars'],excerpt=rec['excerpt'],expires=rec["created"]+86400,
                same=same[:12],same_count=len(same),teacher=c.user['name'])

def _terms(text):
    # Prefix-free two-character postings for CJK and Latin strings, exact match verified on each hit.
    for v in re.findall(r'[a-z0-9\u3400-\u9fff]+',text.lower()):
        for i in range(1,len(v)):yield v[i-1:i+1]

def index_document(c,id,m):
    terms=set(_terms(' '.join(m.values())))
    for (text,) in c.db.execute("SELECT content FROM kb_sections WHERE doc=?",(id,)):
        terms.update(_terms(text))
        require(len(terms)<=150000,'词条过多，请按章节拆分文件',413)
    c.db.executemany('INSERT INTO kb_terms(term,doc) VALUES(?,?)',((v,id) for v in sorted(terms)))

@tool("kb.submit","确认 kb.prepare 的完整元数据与范围，建立可引用的原文索引。private 仅本人可见，team 还需 confirm_team=true。只有允许团队复用的团队资料可生成案例、标准或排期。题目必填课程、适用对象和来源状态。",True)
def submit(c,upload_id:Identifier,details:Details,scope:Literal['private','team'],confirm:bool,confirm_team:bool=False):
    c.need('kb.prepare');c.need('kb.read')
    require(confirm and (scope=='private' or confirm_team),'请本人核对资料、可见范围和复用许可后再确认',422)
    row=found(one(c.db,"SELECT * FROM kb_contributions WHERE owner=? AND id=? AND stage='pending'",(c.uid,upload_id)))
    require(row['created'] and row['created']+86400>now(),'暂存已过期，请重新选择文件',409)
    require(row["sections"] or details.description,"未提取到正文，请补充图片或扫描件说明",422)
    require(not details.exercise or (details.category=='课程' and details.course and details.audience),
            '考题与实训必须填写课程和适用对象',422)
    meta=details.model_dump()
    h.confidential('\n'.join(meta.values()))
    contents=original(upload_id,row["sha"])
    require(contents.is_file() and digest(contents.read_bytes())==row["sha"],'原件校验失败，请重新上传',409)
    prior=one(c.db,"SELECT id FROM kb_contributions WHERE owner=? AND sha=? AND stage=? AND meta=?",
              (c.uid,row['sha'],scope,dump(meta)))
    if prior:
        c.db.execute("UPDATE kb_contributions SET created=0 WHERE id=?",(upload_id,))
        return dict(id=prior['id'],scope=scope,reused=True,detail=DETAIL+prior['id'])
    index_document(c,upload_id,meta)
    update(c.db,"kb_contributions",upload_id,dict(meta=dump(meta),stage=scope,updated=now()))
    h.track_upload(c,'knowledge',upload_id,1,row['agent'],row['device'])
    return dict(id=upload_id,scope=scope,reused=False,detail=DETAIL+upload_id)

def revoke_source_exhibits(c,owner,source_id=None):
    """Close guest grants derived from the author's documents, even on other members' cases."""
    c.db.execute("""WITH sources AS (
          SELECT id FROM kb_contributions WHERE owner=? AND (? IS NULL OR id=?)
        )
        UPDATE case_exhibits SET revoked=?,revoked_by=? WHERE revoked IS NULL AND item IN (
          SELECT id FROM case_files WHERE source_id IN (SELECT id FROM sources)
        )""",(owner,source_id,source_id,now(),c.uid))

@tool("kb.withdraw","撤回本人上传的一份资料或取消未确认暂存，停止检索和下载。引用该资料的案例会失去来源，请先核对影响。",True)
def withdraw(c,id:Identifier,confirm:bool):
    require(confirm,'请确认撤回',422)
    old=found(one(c.db,"SELECT stage FROM kb_contributions WHERE id=? AND owner=? AND stage!='withdrawn' AND created>0",(id,c.uid)))
    if old['stage']=='pending':
        c.db.execute("UPDATE kb_contributions SET created=0 WHERE id=?",(id,))
        return dict(id=id,withdrawn=True)
    revoke_source_exhibits(c,c.uid,id)
    update(c.db,'kb_contributions',id,dict(stage='withdrawn',updated=now()))
    c.db.execute('DELETE FROM kb_terms WHERE doc=?',(id,))
    return dict(id=id,withdrawn=True)

def matches(c,q,category,limit):
    if not c.can('kb.read'):return []
    words=q.lower().split()
    first=next(_terms(q),None)
    # Search metadata even when the keyword is a contributor name or filename.
    out=[];docset=None
    if first:
        docset={r[0] for r in c.db.execute("SELECT doc FROM kb_terms WHERE term=?",(first,))}
    for d in listing(c):
        if category and d["category"]!=category:continue
        meta=' '.join([d['teacher'],d['original_name'],*d['details'].values()]).lower()
        unresolved=[w for w in words if w not in meta]
        part=None
        if unresolved:
            if first and first not in meta and d['id'] not in docset:continue
            for row in c.db.execute("SELECT part,label,content FROM kb_sections WHERE doc=? ORDER BY part",(d['id'],)):
                body=row['content'].lower()
                if all(w in body for w in unresolved):
                    part=dict(row)
                    break
            if not part:continue
        if part:
            from .knowledge import highlight
            w=unresolved[0]
            loc=part['content'].lower().find(w)
            d.update(part=part['part'],offset=max(0,loc-90),heading=part['label'],excerpt=highlight(part['content'],w))
        else:d['excerpt']=d['excerpt'] or d['details']['description'][:350]
        out.append(d)
        if len(out)>=max(50,limit*4):break
    return out

def expire_pending(db):
    # Lifetime applies only to uploads that were never confirmed. Do not remove submitted sources.
    with transaction(db):
        expired=rows(db,"SELECT id,sha FROM kb_contributions WHERE stage='pending' AND created<=? LIMIT 100",(now()-86400,))
        for row in expired:
            db.execute("DELETE FROM kb_contributions WHERE id=? AND stage='pending'",(row['id'],))
    for row in expired:
        path=original(row['id'],row['sha'])
        path.unlink(missing_ok=True)
        with contextlib.suppress(OSError):path.parent.rmdir()
