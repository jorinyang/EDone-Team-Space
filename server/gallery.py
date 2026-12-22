"""Source-pinned, versioned internal cases. Guest editions live in exhibits.py."""
from __future__ import annotations
from collections import Counter
from .core import *
from . import auth, handoffs, knowledge, minutes

Text=Annotated[str,Field(min_length=1,max_length=600)]
class Draft(Model):
    title:Title
    summary:Text
    body:Annotated[str,Field(min_length=1,max_length=45000)]
    boundary:Text
    kind:Label="团队实践"
    industry:Label=""
    company:Label=""
    role:Label=""
    stage:Label="待核实"

def url(id,draft=False):
    return "https://"+auth.HOSTS["case"]+"/case/"+id+("?draft=1" if draft else "")

def plain(text):
    text=re.sub(r"!\[[^\]\n]{0,200}\]\([^\n)]{1,2000}\)|https?://\S+","",text)
    return re.sub(r"[\s|>#*_]+"," ",text).strip(" -•—")

def abridge(text,n):
    text=plain(text)
    return (text[:n-1].rstrip()+"…") if len(text)>n else text

def poster(row):
    """Display actual source statements. Do not infer KPIs or claim impact."""
    chunks=re.split(r"(?m)^#{1,6}\s+([^\n]{1,180})\n",row["body"])
    headings=list(zip(chunks[1::2],chunks[2::2]))
    def pick(pattern):
        return next((b.strip() for t,b in headings if re.search(pattern,t) and plain(b)),"")
    problem=pick("业务问题|适用问题|任务目标|触发输入|背景|痛点|目标|场景")
    path=pick("任务链|推进路径|修正链|实践结构|解决方案|工作流程|执行步骤|做法|业务逻辑")
    people=pick("责任边界|人工复核|人的判断|人机分工|验收标准")
    facts=pick("已有证据|验收证据|已知信息|失败结果|应用价值|结论|结果|原文摘录|资料摘录|要点")
    parts=[]
    steps=re.split(r"(?m)^\s*(?:[0-9]{1,2}[、.．)]|[-*])\s*|[→➡]\s*",path)
    if len(steps)<3:steps=re.split(r"[；。;\n]|(?:，再|，然后)",path or row["summary"])
    for s in steps:
        s=abridge(s.strip(" 。；\r\n"),25)
        if 2<=len(s) and s not in parts:parts.append(s)
        if len(parts)==4:break
    return dict(steps=parts,problem=abridge(problem or row.get("featured") or row["summary"],100),
                human=abridge(people or row.get("role") or row.get("boundary",""),90),
                evidence=abridge(facts or row.get("stage") or row.get("boundary",""),95),
                sections=len(headings))

def raw_source(c,row):
    if row["source_id"].startswith("m_"):
        c.need("minutes.read")
        m=minutes.visible(c,row["source_id"])
        require(row["source_tag"]=="minutes:"+str(m["version"]),"原听记版本已失效",404)
        return "minute",m
    c.need("kb.read")
    doc=knowledge.doc_info(c,row["source_id"])
    require(not doc["restricted"] and doc.get("reusable",True) and "kb:"+doc["sha"]==row["source_tag"],"原资料版本已失效",404)
    return "doc",doc

def case_file(c,id,own=False):
    r=found(one(c.db,"""SELECT f.*,u.name author FROM case_files f JOIN users u ON u.id=f.owner
     AND u.active=1 WHERE f.id=? AND f.archived=0""",(id,)))
    require(r["owner"]==c.uid or (not own and r["team"] is not None),"未找到或无权访问案例",404)
    return r

def edition(c,r,version):
    v=found(one(c.db,"SELECT * FROM case_editions WHERE item=? AND version=?",(r["id"],version)))
    require(digest(v['body'])==v['checksum'],"案例版本校验失败",503)
    own=c.uid==r["owner"] and c.channel!="loop"
    row=parsed(v["body"])
    row.update(id=r["id"],source_id=r["source_id"],part=r["part"],mine=own,author=r["author"],
        source_type="minute" if r["source_id"].startswith("m_") else "doc",
        position=0,version=v["version"],team_version=r["team"],updated=v["created"],featured="",
        detail=url(r["id"],r["team"]!=version),origin="converted")
    if own:row["latest"]=r["latest"]
    return row

def imported(c,id=None):
    if not has_catalog(c.db):return []
    where=" WHERE d.restricted=0"
    if id is not None:where+=" AND x.id=?"
    data=rows(c.db,"""SELECT x.* FROM kb.cases x JOIN kb.docs d ON x.source_id=d.id"""+where+
              " ORDER BY (x.featured!='') DESC,x.position",() if id is None else (id,))
    for r in data:
        r.update(origin="catalog",mine=False,source_type="doc",part=1,detail=url(r["id"]),author="")
    return data

def read(c,id,draft=False,version=None):
    if id.startswith("cs_"):
        r=case_file(c,id)
        own=c.uid==r["owner"] and c.channel!="loop"
        require(own or not (draft or version),"此草稿不可见",404)
        v=version or (r["latest"] if own and (draft or r["team"] is None) else r["team"])
        require(v is not None,"该案例尚未发布",404)
        raw_source(c,r)
        return edition(c,r,v)
    require(not draft and version is None,"此案例来自归档",404)
    found_rows=imported(c,id)
    return found(found_rows[0] if found_rows else None)

def active_tag(r):
    if r["origin"]=="converted":
        require(r["version"]==r["team_version"],"先将当前版本发布到团队",409)
    return digest(dump({k:r.get(k) for k in ("id","source_id","version","title","body","boundary","summary","company","kind","industry","role","stage")}))

def live_items(c,mine):
    if not mine:yield from imported(c)
    if c.channel=="loop" and mine:return
    sql="""SELECT f.*,u.name author FROM case_files f JOIN users u ON f.owner=u.id AND u.active=1
     WHERE f.archived=0 AND """+("f.owner=?" if mine else "f.team IS NOT NULL")+" ORDER BY f.updated DESC,f.id"
    for r in rows(c.db,sql,(c.uid,) if mine else ()):
        try:raw_source(c,r)
        except Problem as e:
            if e.status in (403,404):continue
            raise
        yield edition(c,r,r["latest"] if mine else r["team"])

@tool("case.list","浏览团队案例画廊。按行业、类型、职能、作者或关键词查找，mine 仅查看我转换的案例，featured 只看精选。",loop=True)
def cases(c,q:Query="",kind:Label="",industry:Label="",role:Label="",featured:bool=False,mine:bool=False,
          limit:Limit=60,offset:Offset=0):
    can_read=c.can("case.read")
    items=[];total=0;facets={k:Counter() for k in ("kind","industry","role")}
    count=selected=0
    words=q.lower().split()
    for row in live_items(c,mine):
        count+=1;selected+=int(bool(row.get("featured")))
        for k,counts in facets.items():
            if row.get(k):counts[row[k]]+=1
        if featured and not row.get("featured"):continue
        if any(v and row.get(k)!=v for k,v in [("kind",kind),("industry",industry),("role",role)]):continue
        fields=["title","company","summary","industry","role","kind","stage","author"]
        if can_read:fields.append("body")
        haystack=" ".join(str(row.get(k) or "") for k in fields).lower()
        if not all(w in haystack for w in words):continue
        total+=1
        if offset<total<=offset+limit:
            if can_read and c.channel=="web":row["poster"]=poster(row)
            row.pop("body",None)
            items.append(row)
    return dict(items=items,total=total,all=count,selected=selected,facets={k:[dict(name=n,count=i)
                for n,i in counts.most_common()] for k,counts in facets.items()})

@tool("case.read","读取案例、原始资料编号和引用限制，draft 读取本人当前草稿，version 回看本人指定版本。",loop=True)
def get_case(c,id:Identifier,draft:bool=False,version:Revision|None=None):
    r=read(c,id,draft,version)
    r.update(poster=poster(r))
    if c.can("case.exhibit") and (r["origin"]=="catalog" or r["team_version"]==r["version"]):
        r["item_tag"]=active_tag(r)
    if r.get("mine") and c.channel=="web":
        r['history']=[dict(version=v["version"],created=v["created"],title=parsed(v["body"])["title"])
          for v in rows(c.db,"SELECT version,created,body FROM case_editions WHERE item=? ORDER BY version DESC LIMIT 100",(id,))]
    return r


def source_material(c,source_id,part):
    if source_id.startswith("m_"):
        c.need("minutes.read")
        require(part==1,"听记使用第 1 段",422)
        m=minutes.visible(c,source_id)
        rec=minutes.load_minutes(m)
        require(digest(minutes.handoff_text(rec))==handoffs.revision(c,source_id,m['version'])["sha"],
                "原听记校验失败",503)
        content=rec.get("summary") or rec["transcript"]
        return ("minutes:"+str(m["version"]),m["title"],"听记","纪要" if rec.get("summary") else "转写",content)
    c.need("kb.read")
    row=knowledge.doc_info(c,source_id)
    require(not row["restricted"],"受限资料不能转为案例")
    require(row.get("reusable",True),"未获团队复用许可，暂不能转为案例")
    table,column,value=knowledge.live.passage_source(row)
    start=rows(c.db,f"SELECT part,label,content FROM {table} WHERE {column}=? AND part>=? ORDER BY part LIMIT 12",
               (value,part))
    if part>1:require(start and start[0]["part"]==part,"未找到选中的原文段落",404)
    content="\n\n".join(x["content"] for x in start) or row["excerpt"]
    label=" · ".join(x for x in [row["category"],f"第 {part} 段起",start[0]["label"] if start else ""] if x)
    title=re.sub(r"\.[a-zA-Z0-9]{1,8}$","",row["name"]) or row["name"]
    return ("kb:"+row["sha"],title,row["category"],label,content)

def make_draft(title,kind,label,text):
    text=text.strip()
    # Preserve provenance and exact notes. No inference about evidence or impact.
    excerpt=text[:14500].rstrip()
    if len(excerpt)<len(text):excerpt+="\n\n…（所选片段结束，更多内容请查原资料）"
    lines=[plain(line) for line in text[:5000].splitlines() if not line.startswith(("#","!["))]
    summary=next((s for s in lines if len(s)>=22 and s!=title),"")
    if not summary:summary=abridge(excerpt,260) or title
    if not excerpt:excerpt="本条资料没有可直接摘取的文字。请打开原件补充关键信息。"
    body=f"### 资料摘录\n\n{flat(label,150)}\n\n{excerpt}"
    boundary="仅供团队复核。对外使用须核对原始授权与引用范围，另行撰写脱敏稿。"
    limits=re.search(r"(?m)^\|?\s*(?:对外使用|引用限制|适用边界|可见范围)\s*[|：:]\s*([^\r\n|]{2,280})",text[:5000])
    if limits:boundary=limits[1].strip()+"\n"+boundary
    return Draft(title=flat(title,140) or '待核对的案例',summary=abridge(summary,260) or '请回看原资料',
                 kind=kind+"摘编",stage="原文摘录，待复核",boundary=boundary,body=body)

def save(c,id,version,content):
    data=content.model_dump()
    if not data["kind"]:data["kind"]="团队实践"
    handoffs.confidential("\n".join(data.values()))
    body=dump(data)
    insert(c.db,"case_editions",dict(item=id,version=version,body=body,checksum=digest(body),created=now()))
    update(c.db,"case_files",id,dict(latest=version,updated=now()))
    return dict(id=id,version=version,detail=url(id,True))

@tool("case.convert","将一份可见资料或已发布钉钉听记摘编为个人案例草稿。默认取开头，part 可选原文起始段。重复点击复用当前草稿，不会向外发布。",True)
def convert(c,source_id:Identifier,part:Annotated[int,Field(ge=1,le=500000)]=1):
    c.need("case.read")
    tag,title,kind,label,text=source_material(c,source_id,part)
    old=one(c.db,"""SELECT id,latest FROM case_files WHERE archived=0 AND
        owner=? AND source_id=? AND source_tag=? AND part=?""",(c.uid,source_id,tag,part))
    if old:return dict(id=old["id"],version=old["latest"],detail=url(old["id"],True),reused=True)
    id=key("cs_")
    insert(c.db,"case_files",dict(id=id,owner=c.uid,source_id=source_id,source_tag=tag,part=part,
            latest=1,created=now(),updated=now()))
    return dict(save(c,id,1,make_draft(title,kind,label,text)),reused=False)

@tool("case.update","保存自己案例的新草稿，传入最新 version 和完整 content。团队已发布版本保持不变。",True)
def edit(c,id:Identifier,version:Revision,content:Draft):
    c.need("case.read")
    row=case_file(c,id,True)
    raw_source(c,row)
    require(row["latest"]==version,"草稿有新版本，请刷新后再编辑",409)
    return save(c,id,version+1,content)

def revoke_all(c,id):
    return c.db.execute("UPDATE case_exhibits SET revoked=?,revoked_by=? WHERE item=? AND revoked IS NULL",
                        (now(),c.uid,id)).rowcount

@tool("case.publish","用户确认后在团队画廊发布本人的指定草稿。换版会撤销旧版对外链接。",True)
def publish(c,id:Identifier,version:Revision,confirm_team:bool):
    c.need("case.read")
    require(confirm_team,"请先确认团队可见范围",422)
    f=case_file(c,id,True)
    raw_source(c,f)
    require(f["latest"]==version,"草稿有新版本，需复核后再发布",409)
    edition(c,f,version)
    revoked=0
    if f["team"]!=version:
        revoked=revoke_all(c,id)
        update(c.db,"case_files",id,dict(team=version,updated=now()))
    return dict(id=id,version=version,detail=url(id),revoked=revoked)

@tool("case.withdraw","按当前团队版本撤回已发布案例及对外链接，作者仍保留个人草稿。",True)
def withdraw(c,id:Identifier,version:Revision):
    row=case_file(c,id)
    require(row["owner"]==c.uid or c.admin)
    require(row["team"]==version,"团队版本已有变化",409)
    update(c.db,"case_files",id,dict(team=None,updated=now()))
    return dict(id=id,withdrawn=True,revoked=revoke_all(c,id))

@tool("case.archive","归档不再需要的个人草稿。已发布的案例须先撤回。",True)
def archive(c,id:Identifier,version:Revision):
    row=case_file(c,id,True)
    require(row["team"] is None,"请先撤回团队版本",409)
    require(row["latest"]==version,"草稿有新版本，请刷新后复核",409)
    update(c.db,"case_files",id,dict(archived=1,updated=now()))
    return dict(id=id,archived=True,revoked=revoke_all(c,id))
