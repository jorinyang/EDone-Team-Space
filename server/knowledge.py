"""Search approved member contributions, snapshot documents and published minutes."""
from __future__ import annotations
import subprocess, threading
from .core import *
from . import auth, minutes, retrieval, contributions as live
from collections import Counter

Category=Literal['案例','课程','方法论','听记']
MAX_SAG=threading.BoundedSemaphore(3)
DEEP=threading.BoundedSemaphore(1)
def kb(c):require(has_catalog(c.db),"知识库正在准备",503)
def visibility(c):
    return "1" if c.admin else "restricted=0"
def public(c,row):
    # Only opaque ids appear as download URLs, never a storage path or signed source link.
    r=dict(row)
    r.update(thumbnail="/files/thumb/"+row['id'] if row['thumb'] and not row['restricted'] else "",
             detail=live.DETAIL+row['id'],type="doc")
    if not c.admin:r.pop('sha',None)
    return r

@tool("kb.stats","读取知识库实际分类、资料覆盖范围与索引概况。",loop=True)
def stats(c):
    attached=has_catalog(c.db)
    data=parsed(scalar(c.db,"SELECT v FROM kb.build WHERE k='stats'"),{}) if attached else {}
    records=rows(c.db,"SELECT k.sha,k.meta,u.name teacher,k.filename"+live.VISIBLE,(c.uid,)) if c.can("kb.read") else []
    for row in records:
        row.update(category=parsed(row["meta"])["category"],format=Path(row["filename"]).suffix[1:].lower())
    if attached:records+=rows(c.db,"SELECT sha,category,teacher,format FROM kb.docs WHERE "+visibility(c))
    def count(field):return [{field:name,'n':n} for name,n in Counter(r[field] for r in records).most_common()]
    docs=len(records)
    ms=scalar(c.db,"SELECT count(*) FROM minutes m JOIN users u ON u.id=m.owner AND u.active=1 WHERE m.active=1") if c.can('minutes.list') else 0
    return dict(total=docs+ms,documents=docs,unique_documents=len({r['sha'] for r in records}),
                categories={**Counter(r['category'] for r in records),'听记':ms},
                teachers=count('teacher'),
                formats=count('format'),
                minutes=ms,snapshot=data.get("snapshot"),cases=data.get("cases",0),
                skills=data.get('skills',0),build=data if c.admin else None)

def doc_info(c,id):
    if id.startswith("kd_"):return live.lookup(c,id)
    kb(c)
    return found(one(c.db,"SELECT * FROM kb.docs WHERE id=? AND "+visibility(c),(id,)))
def file_path(row):
    if row.get('origin')=='contribution':return live.original(row["id"],row["sha"])
    return ROOT/"blobs"/row["sha"][:2]/row["sha"]
def filename(row):
    if row.get('original_name'):return row['original_name']
    ext=row['format']
    name=re.sub(r'[\r\n\\/:*?"<>|\x00-\x1f]','_',row['name'])[:130]
    if ext=='hlink':ext='json'
    return name if name.lower().endswith('.'+ext) else name+'.'+ext
def office_export(row):
    if row.get('original_format')!='adoc' or not re.fullmatch('[a-zA-Z0-9_-]+',row['id']):return None
    base=ROOT/'office'
    manifest=base/'manifest.json'
    if not manifest.is_file():return None
    info=parsed(manifest.read_text(encoding='utf8')).get(row['id'])
    if not info or info.get('review') or info['source_sha']!=row['sha']:return None
    file=base/(row['id']+'.docx')
    if not file.is_file() or file.stat().st_size!=info['bytes']:return None
    return dict(name=filename({**row,"format":"docx"}),size=info['bytes'],sha256=info['sha'],
                url="https://"+auth.HOSTS["api"]+"/files/office/"+row['id'])
def preview(c,row):
    r=public(c,row)
    path=file_path(row)
    r.update(available=path.exists() and path.stat().st_size==row['size'],filename=filename(row))
    if row.get("original_format")=="adoc" and c.can("kb.download"):r['word']=office_export(row)
    return r

@tool("kb.list","按分类、文件类型、教师来源和标题浏览资料目录，支持分页。")
def list_docs(c,q:Query="",category:Category|None=None,teacher:Label="",format:Label="",limit:Limit=28,offset:Offset=0,
              grouped:bool=True,collection:Literal['','exercises','mine','duplicates']='',
              course:Label="",exercise:Label="",audience:Label="",material:Label=""):
    if category=='听记':
        c.need("minutes.list")
        return minutes.list_minutes(c,q,False,limit,offset)
    # Filter by permission first. A restricted twin never adds to the visible count.
    candidates=[]
    if has_catalog(c.db) and collection not in ('exercises','mine'):
        cond=""" WHERE (? IS NULL OR category=?) AND (?='' OR teacher=?) AND (?='' OR format=?)
         AND (?='' OR instr(lower(name||' '||path),lower(?))>0) AND """+visibility(c)
        candidates=rows(c.db,"SELECT id,sha,updated FROM kb.docs"+cond,(category,category,teacher,teacher,format,format,q,q))
    for d in live.listing(c):
        m=d['details']
        if collection=='mine' and not d['owner_view']:continue
        if collection=='exercises' and not m['exercise']:continue
        if (category and category!=d['category']) or (teacher and d['teacher']!=teacher) or (format and d['format']!=format):continue
        if any(value and value.lower() not in m[key].lower() for key,value in (
            ('course',course),('audience',audience),('exercise',exercise),('material',material))):continue
        if q.lower() not in ' '.join([d['teacher'],d['path'],d['original_name'],*m.values()]).lower():continue
        candidates.append(d)
    by_hash=Counter(d['sha'] for d in candidates)
    selected=[];seen=set()
    def normalized_date(d):
        stamp=d['updated'] or 0
        return stamp/1000 if stamp>100000000000 else stamp
    for d in sorted(candidates,key=lambda x:(-normalized_date(x),x['id'])):
        if collection=='duplicates' and by_hash[d['sha']]<2:continue
        if (grouped or collection=='duplicates') and d['sha'] in seen:continue
        seen.add(d['sha']);selected.append(d)
    items=[]
    for d in selected[offset:offset+limit]:
        row=d if d.get('origin') else doc_info(c,d['id'])
        item=dict(public(c,row),source_count=by_hash[d['sha']])
        items.append(item)
    return dict(items=items,total=len(selected),sources=sum(by_hash[v] for v in seen),grouped=grouped)
@tool("kb.read","读取知识库资料原文、页码与资料来源。part 为从 1 开始的段落编号，长文可按 next 续读。",loop=True)
def read_doc(c,id:Identifier,part:Annotated[int,Field(ge=1,le=500000)]=1,offset:minutes.LargeOffset=0,limit:minutes.Block=22000):
    if id.startswith("m_"):
        c.need("minutes.read")
        return minutes.get(c,id,"all",offset,limit)
    row=doc_info(c,id)
    out=preview(c,row)
    parts=[];remain=limit;nxt=None
    if c.can("kb.list"):out['sources']=live.same_sources(c,row['sha'])
    table,column,value=live.passage_source(row)
    for p in c.db.execute(f'SELECT * FROM {table} WHERE {column}=? AND part>=? ORDER BY part LIMIT 101',(value,part)):
        start=offset if p['part']==part else 0
        if remain<=0 or len(parts)>=100:
            nxt={'part':p['part'],'offset':0};break
        seg=p['content'][start:start+remain]
        parts.append(dict(part=p['part'],label=p['label'],content=seg,offset=start,lines=[p['first_line'],p['last_line']]))
        remain-=len(seg)
        if len(p['content'])>start+len(seg):
            nxt=dict(part=p['part'],offset=start+len(seg));break
    return dict(out,parts=parts,next=nxt)

@tool("kb.check","按知识标准检查可访问资料的分类、出处、内容规模与归档可用性。可设为工作流的强制前置步骤，未通过即停止。",loop=True)
def check_source(c,id:Identifier,category:Category|None=None,min_chars:Annotated[int,Field(ge=1,le=1000000)]=1,
                 require_original:bool=True,allow_ocr:bool=True,strict:bool=True):
    c.need('kb.read')
    if id.startswith("m_"):
        c.need("minutes.read")
        record=minutes.visible(c,id)
        row=minutes.summary(record,c)
        minutes.load_minutes(record)
        row['chars']=row['summary_size']+row['transcript_size']
        row['sections']=int(row['summary_size']>0)+int(row['transcript_size']>0)
        ready=True
    else:
        row=preview(c,doc_info(c,id))
        ready=row['available'] and row['format']!='hlink'
    checks={
        '可追溯的来源':bool(row.get('source') and row.get('teacher') and row.get('name')),
        '分类符合要求':row['category'] in ('案例','课程','方法论','听记') and (not category or row['category']==category),
        '正文可定位':row['sections']>0 and row['chars']>=min_chars and row['quality']!='仅元数据',
        '归档可读取':not require_original or ready,
        '文本来源符合要求':allow_ocr or row['quality'] not in ('图像说明','含识别文本'),
        '可供团队使用':not row.get('restricted',False) and row.get('reusable',True),
    }
    failed=[k for k,v in checks.items() if not v]
    if strict and failed:
        detail=f"。正文 {row['chars']} 字，要求至少 {min_chars} 字" if row['chars']<min_chars else ""
        require(False,"资料检查未通过，请复核以下要求　"+"、".join(failed)+detail,422)
    return dict(id=id,status="待修订" if failed else "已通过",category=row["category"],checks=checks,
                quality=row['quality'],chars=row['chars'],total=len(checks)-len(failed),failed=failed)
@tool("kb.download","获取归档原件的受保护下载路径与 SHA-256。在线文档默认 Markdown，也可设置 variant=docx。下载时仍需本人令牌。")
def download(c,id:Identifier,variant:Literal["original","docx"]="original"):
    row=doc_info(c,id)
    require(not row['restricted'] or c.admin or row.get('owner_view'),'受限原件仅可由管理员在网页端复核')
    if variant=="docx":return dict(id=id,**found(office_export(row),"没有可下载的 Word 导出件"))
    require(preview(c,row)['available'],'原件仍在转存或待校验',409)
    if row.get("origin")=="contribution":
        require(digest(file_path(row).read_bytes())==row['sha'],'资料原件校验未通过',503)
    return dict(id=id,name=filename(row),size=row['size'],sha256=row['sha'],url="https://"+auth.HOSTS["api"]+"/files/kb/"+id)

def sag(query,mode,category,n):
    limit=DEEP if mode=="deep" else MAX_SAG
    require(limit.acquire(timeout=3),"检索队列繁忙，请稍后重试",503)
    try:
        exe=BIN/"sag"
        require(exe.exists(),"SAG-Wiki CLI 尚未就绪",503)
        idx=KNOWLEDGE/"index"
        cmd=[str(exe),"--mode",mode,"--path",str(idx/category if category else idx),"--json","-c","-m",str(min(n,100))]
        if mode=='deep':cmd.extend(["--hops","1"])
        cmd+=['--timeout','70' if mode=="deep" else '15','--',query]
        # Do not pass web credentials to the indexer, or allow config to leave this host.
        env=dict(PATH="/usr/bin:/bin",HOME=str(ROOT/"home"),SAG_DATA_DIR=str(ROOT/"sagdata"),
                 LANG="C.UTF-8",NO_PROXY="127.0.0.1,localhost")
        try:
            result=subprocess.run(cmd,env=env,cwd=str(KNOWLEDGE),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,timeout=78 if mode=="deep" else 19,check=True)
            return json.loads(result.stdout)['results']
        except (OSError,subprocess.SubprocessError,ValueError,KeyError):raise Problem(503,'SAG-Wiki 检索暂不可用') from None
    finally:limit.release()
def highlight(text,q):
    text=re.sub(r'\s+',' ',text).strip()
    i=text.lower().find(q.lower())
    if i<0:
        words=re.findall('[a-zA-Z0-9]{2,}|[一-龥]{2}',q)
        i=next((text.lower().find(w.lower()) for w in words if w.lower() in text.lower()),0)
    at=max(i-55,0)
    return ('…' if at else '')+text[at:at+300]+('…' if len(text)>at+300 else '')
def search_hit(c,item,category,q):
    name=Path(item['absolute_path']).stem
    loc=dict(start_line=item["start_line"],end_line=item["end_line"],heading=item.get("heading","")[:250])
    if token:=re.fullmatch(r'(m_[0-9a-f]{20})-v([0-9]+)',name):
        if category not in ("听记",None) or not c.can('minutes.read') or not c.can('minutes.list'):return None
        try:m=minutes.visible(c,token[1])
        except Problem:return None
        if m['version']!=int(token[2]):return None
        return dict(minutes.summary(m,c),excerpt=highlight(item['content'],q),**loc)
    row=one(c.db,"SELECT * FROM kb.docs WHERE id=? AND restricted=0",(name,))
    if not row or (category and category!=row["category"]):return None
    r=public(c,row)
    part=one(c.db,"SELECT part,first_line,content FROM kb.passages WHERE sha=? AND first_line<=? ORDER BY part DESC LIMIT 1",(row["sha"],max(6,loc["start_line"])))
    pos=0
    if part:
        mark=str(item["content"]).strip().split("\n")[0][:60]
        if mark:pos=max(0,part["content"].find(mark))
    return dict(r,excerpt=highlight(item['content'],q),part=part["part"] if part else 1,offset=max(0,pos-90),**loc)

@tool("kb.search","在 SAG-Wiki 中查找有页码的证据。fast 无模型，deep 使用 ECS 本机重排并扩展检索，结果附来源和片段。",loop=True)
def search(c,q:Annotated[str,Field(min_length=1,max_length=180)],mode:Literal["fast","deep"]="fast",
           category:Category|None=None,limit:Annotated[int,Field(ge=1,le=40)]=12):
    attached=has_catalog(c.db);start=time.monotonic()
    if category=="听记":c.need('minutes.read');c.need("minutes.list")
    engine="SAG-Wiki / "+mode
    note=""
    q=flat(q,180)
    require(q,"请填写检索内容",422)
    batches=[]
    def add(kind,weight,items):
        visible=[r for r in items if r]
        if visible:batches.append((kind,weight,visible))
    def query_sag(kind,n,weight):
        if not attached:return False
        try:raw=sag(q,kind,category,n)
        except Problem:return False
        add(kind,weight,(search_hit(c,hit,category,q) for hit in raw))
        return True
    fast=query_sag("fast",max(36,limit*3),.49 if mode=='fast' else .41)
    if mode=='deep':
        deep=query_sag('deep',min(30,max(16,limit*2)),.43)
        if fast and deep:engine='SAG-Wiki / deep + fast'
        elif fast:
            engine='SAG-Wiki / fast';note='深度服务暂不可用，已用服务器快速检索'
        elif not deep:engine='目录与原文'
    elif not fast:engine='目录与原文'
    if engine=='目录与原文':note='SAG 服务暂不可用，使用原文匹配'
    # Direct title matches should be findable even when documents contain no machine-readable text.
    if category!='听记':
        current=live.matches(c,q,category,limit)
        if current:
            add('member',.51,(public(c,item)|dict(sha=item['sha']) for item in current))
            engine+=' + 成员资料'
    if attached and category!='听记':
        matches=rows(c.db,"SELECT * FROM kb.docs WHERE restricted=0 AND (? IS NULL OR category=?) AND instr(lower(name),lower(?))>0 ORDER BY length(name),updated DESC LIMIT ?",(category,category,q,max(16,limit)))
        add('title',.18,(public(c,r) for r in matches))
    if category in (None,'听记') and c.can('minutes.list') and c.can("minutes.read"):
        # Publications are searchable immediately even while the local index refreshes.
        matches=[]
        for m in rows(c.db,"""SELECT m.*,u.name author FROM minutes m JOIN users u ON u.id=m.owner AND u.active=1
          JOIN sessions s ON s.id=m.id AND s.published=m.version AND s.withdrawn=0
          LEFT JOIN index_queue j ON j.id=m.id WHERE m.active=1 AND
          (j.id IS NOT NULL OR m.updated>? OR instr(lower(m.title),lower(?))>0 OR ?=1) ORDER BY m.updated DESC LIMIT 100""",(now()-240,q,int(not batches))):
            if len(matches)>=limit:break
            text=minutes.serialize(minutes.load_minutes(m))
            if q.lower() in text.lower():matches.append(dict(minutes.summary(m,c),excerpt=highlight(text,q)))
        add('minutes',.25,matches)
    if attached and category!='听记' and not any(b[0] in ('fast','deep','title') for b in batches):
        hits=rows(c.db,"""SELECT d.id,p.part,p.content,p.label FROM kb.passages p JOIN kb.docs d ON p.sha=d.sha
            WHERE d.restricted=0 AND (? IS NULL OR d.category=?) AND instr(lower(p.content),lower(?))>0 LIMIT ?""",(category,category,q,limit*3))
        snippets=[]
        for hit in hits:
            r=public(c,doc_info(c,hit['id']))
            snippets.append(dict(r,part=hit['part'],heading=hit['label'],excerpt=highlight(hit['content'],q)))
        add('exact',.25,snippets)
        if snippets and not note:note="已补充原文精确匹配"
    for _,_,records in batches:
        for r in records:
            if r.get('type')=='doc' and not r.get('sha'):
                r['sha']=scalar(c.db,'SELECT sha FROM kb.docs WHERE id=?',(r['id'],))
    items=retrieval.merge(q,batches,limit)
    if c.can('kb.list'):
        for item in items:
            if item.get("sha") and item.get('type')=='doc':
                item['source_count']=len(live.same_sources(c,item['sha']))
    if not c.admin:
        for row in items:row.pop('sha',None)
    return dict(items=items,engine=engine,note=note,elapsed_ms=int((time.monotonic()-start)*1000))



# Register gallery tools in all consumers, including the loop worker.
from . import gallery as gallery
