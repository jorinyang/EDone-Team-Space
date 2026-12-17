"""Build an auditable read-only knowledge snapshot on ECS. No network calls."""
from __future__ import annotations
import argparse, collections, hashlib, io, json, os, re, sqlite3, sys, time, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server.skillpack import manifest, read_package

def read(p):return json.loads(p.read_text(encoding='utf8'))
def join(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'))

def classify(r):
    # Explicit folder categories win over heuristics. Retain artifact provenance.
    for component in r['path'][1:]:
        if component in ('案例','课程','方法论'):return component
    if re.search('案例|case',r['name'],re.I):return '案例'
    if re.search('教案|讲义|课程|课件|培训|course',r['name'],re.I):return '课程'
    return '方法论'

def db_schema(c):
    c.executescript("""
    CREATE TABLE docs(id TEXT PRIMARY KEY,sha TEXT,size INTEGER,name TEXT,path TEXT,source TEXT,updated INTEGER,
                      format TEXT,original_format TEXT,thumb INTEGER,category TEXT,teacher TEXT,chars INTEGER,
                      sections INTEGER,quality TEXT,restricted INTEGER,excerpt TEXT,duplicate INTEGER);
    CREATE INDEX file_hash ON docs(sha);
    CREATE INDEX updated_time ON docs(updated DESC);
    CREATE INDEX categories ON docs(category,teacher);
    CREATE TABLE passages(sha TEXT,part INTEGER,label TEXT,content TEXT,first_line INTEGER,last_line INTEGER,PRIMARY KEY(sha,part));
    CREATE TABLE cases(id TEXT PRIMARY KEY,position INTEGER,source_id TEXT,title TEXT,company TEXT,kind TEXT,industry TEXT,
                      role TEXT,stage TEXT,summary TEXT,featured TEXT,boundary TEXT,body TEXT);
    CREATE TABLE imported_skills(id TEXT PRIMARY KEY,meta TEXT,sources TEXT,normalized TEXT);
    CREATE TABLE build(k TEXT PRIMARY KEY,v TEXT);
    """)
def insert(c,table,row):
    c.execute('INSERT INTO '+table+'('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',list(row.values()))
def preview_text(txt):
    txt=re.sub(r'https?://\S+|\[已隐去密钥\]|(?:[0-9a-zA-Z+/=_-]{60,})','',txt)
    return re.sub(r'[\s#*|>_\-]{1,}',' ',txt).strip()[:165]
def write_index(store,rel,text):
    dest=store/rel
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists() or dest.read_text(encoding='utf8')!=text:dest.write_text(text,encoding='utf8',newline='\n')
def compile(root,out):
    catalog=read(root/'catalog.json')
    visuals=read(root/'visual_notes.json') if (root/'visual_notes.json').is_file() else {}
    counts=collections.Counter(r['sha'] for r in catalog)
    out.mkdir(parents=True,exist_ok=True)
    tmp=out/('build-'+str(time.time_ns())+'.sqlite')
    db=sqlite3.connect(tmp)
    db_schema(db)
    written=set();stats=collections.Counter()
    for record in catalog:
        row=record.copy()
        h=row['sha'];nid=row['id'];cat=classify(row)
        assert re.fullmatch('[0-9a-f]{64}',h) and re.fullmatch('[A-Za-z0-9_-]+',nid)
        t=read(root/'text'/(h+'.json'))
        assert t['sha']==h
        restricted=row['restricted']
        # Redacted sources keep an inventory entry without searchable sensitive content.
        parts=[] if restricted else t["sections"]
        if restricted:quality="受限原件"
        elif row['format']=='hlink':quality='钉钉入口'
        elif not t['chars'] and h in visuals and visuals[h]['format']==row['format']:
            quality="图像说明"
            parts=[("图像说明 · 整理时补充",visuals[h]["caption"])]
            row["thumb"]=(root/'thumb'/(h+'.webp')).is_file()
        elif not t['chars']:quality="仅元数据"
        elif t["phase"] in ("pdfocr","slides","ocr"):quality='含识别文本'
        elif row["original_format"]=='adoc':quality="钉钉文档导出"
        else:quality="原文提取"
        row.update(category=cat,teacher=row['path'][0],path=' / '.join(row['path']),chars=sum(len(p[1]) for p in parts),
                   sections=len(parts),quality=quality,excerpt=preview_text(' '.join(s[:600] for _,s in parts[:4])),
                   duplicate=counts[h])
        insert(db,"docs",row)
        stats[cat]+=1;stats[quality]+=1;stats["bytes"]+=row['size']
        if h not in written:stats["unique_bytes"]+=row['size']
        # Titles and provenance precede the exact page text. Keep line numbers for citations.
        lines=['# '+row['name'],'',f"{cat} · {row['path']}",'来源编号 '+nid+' · '+quality,'']
        for i,(label,content) in enumerate(parts,1):
            first=len(lines)+1
            lines.extend(['## '+label,''])
            lines.extend(content.replace('\r','').split('\n'));lines.append('')
            if h not in written:
                db.execute('INSERT INTO passages VALUES(?,?,?,?,?,?)',(h,i,label,content,first,len(lines)))
        if cat=="案例" and not restricted and parts:
            case=read(root/'cases'/(nid+'.json')) if (root/'cases'/(nid+'.json')).is_file() else {}
            meta={k:case.get(k,'') for k in ('company','industry','role','stage','featured')}
            insert(db,'cases',dict(id='case_'+nid,source_id=nid,position=len(written)+1,
                title=case.get('title',row['name']),kind=case.get('kind','演示案例'),
                summary=case.get('summary',row['excerpt']),boundary=case.get('boundary','仅在授权范围内引用。'),
                body='\n\n'.join(part[1] for part in parts),**meta))
        write_index(out/'index',Path(cat)/(nid+'.md'),'\n'.join(lines))
        written.add(h)
    abilities=read(root/'abilities.json')
    for key,val in abilities.items():
        assert re.fullmatch('[0-9a-f]{24}',key)
        data=(root/'skills'/(key+'.zip')).read_bytes()
        meta=manifest(read_package(data,key+'.zip'))
        if key!=meta['id']:raise ValueError("技能摘要不匹配")
        db.execute('INSERT INTO imported_skills VALUES(?,?,?,?)',(key,join(meta),join(val['sources']),val.get('normalized','')))
    stats['cases']=db.execute('SELECT count(*) FROM cases').fetchone()[0]
    stats.update(sources=len(catalog),unique=len(counts),skills=len(abilities),blocked_skills=len(read(root/'quarantine.json')),
                 characters=db.execute('SELECT coalesce(sum(length(content)),0) FROM passages').fetchone()[0],
                 snapshot=max(r['updated'] for r in catalog),built=int(time.time()))
    db.execute('INSERT INTO build VALUES (?,?)',('stats',join(stats)))
    db.commit()
    if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('索引快照完整性检查失败')
    db.close()
    # Remove retired files only from this generated index, after a complete rebuild.
    valid={(classify(r),r['id']) for r in catalog}
    for path in (out/'index').glob('*/*.md'):
        if path.parent.name not in {'案例','课程','方法论'}:continue
        if (path.parent.name,path.stem) not in valid and re.fullmatch('[A-Za-z0-9_-]+',path.stem):
            path.unlink()
    tmp.replace(out/'catalog.sqlite')
    print(join(stats))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('evidence',type=Path);p.add_argument('destination',type=Path)
    a=p.parse_args();compile(a.evidence,a.destination)
