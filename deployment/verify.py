"""Read-only checks for the EDone deployment. Prints aggregate results only."""

from __future__ import annotations
import argparse, contextlib, hashlib, json, os, re, sqlite3, subprocess, sys, time
from pathlib import Path

HERE=Path(__file__).resolve().parent
APP=HERE.parent
OPT=Path("/opt/edone")
DATA=Path("/srv/edone")
SERVICES=("edone-web","edone-worker","edone-courses","edone-sag","edone-rank")
SITES="work kb case context ability project courses mcp auth api static".split()
PINNED={
    "bin/sag":"346710e5ae5b81df3f4d17bba91e2c88e879843959a53fa7ca052450e8d13ac4",
    "models/model.onnx":"6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b",
    "models/tokenizer.json":"62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
    "vendor/yscot-84989be.tar.gz":"852620f75535b045df0d2c54875432d668adfd289672f794257808e1ab7969be",
}
class Failure(Exception):pass

def must(test,label):
    if not test:raise Failure(label)

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,"sha256").hexdigest()

def quiet(*args,timeout=30,cwd=APP):
    proc=subprocess.run(args,cwd=cwd,timeout=timeout,capture_output=True,stdin=subprocess.DEVNULL)
    must(proc.returncode==0,Path(args[0]).name+" failed")
    return proc.stdout.decode("utf8").strip()

def host_checks():
    must(os.geteuid()==0,"use root to check service configuration")
    for n in (*SERVICES,'nginx','certbot.timer'):
        must(quiet('systemctl','is-active',n)=='active','inactive '+n)
        must(quiet('systemctl','is-enabled',n)=='enabled','disabled '+n)
    for name in SERVICES:
        unit=name+'.service'
        must(sha(HERE/unit)==sha(Path('/etc/systemd/system')/unit),'unit changed '+name)
    must(sha(HERE/'edone.nginx')==sha(Path('/etc/nginx/sites-enabled/edone')),'nginx config drift')
    quiet('nginx','-t')
    for filename in ['bridge.env','ding.env']:
        p=Path('/etc/edone')/filename
        st=p.stat()
        must(p.is_file() and not p.is_symlink() and st.st_uid==0 and not st.st_mode&0o077,'configuration permission')
    for rel,expected in PINNED.items():must(sha(OPT/rel)==expected,'artifact changed '+rel)
    cert='/etc/letsencrypt/live/edone/fullchain.pem'
    quiet('openssl','x509','-noout','-checkend','604800','-in',cert)
    expiry=quiet('openssl','x509','-noout','-enddate','-in',cert).split('=',1)[1]
    entry=(OPT/'site/index.html').read_text()
    assets=re.findall(r'(?:src|href)="(/assets/[a-zA-Z0-9_.-]+)"',entry)
    must(len(assets)>=2 and all((OPT/'site'/x.lstrip('/')).is_file() for x in assets),'incomplete frontend')
    for sub in SITES:
        name=sub+'.team.example.test'
        def http(path,check=False,post=False):
            opts=['curl','--noproxy','*','--connect-timeout','5','--max-time','15','--resolve',name+':443:127.0.0.1','-sS']
            if not check:opts+=['-o','/dev/null','-w','%{http_code}']
            if post:opts+=['-H','content-type: application/json','-d','{}']
            return quiet(*opts,'https://'+name+path)
        must(json.loads(http('/healthz',True))==dict(ok=True,service=sub),'host routing '+name)
        if sub in ('mcp','api'):
            for path in ('/mcp','/mcp/full'):
                must(http(path,post=True)=='401','guest MCP')
        if sub=='api':
            must(http('/a2a',post=True)=='401','guest A2A')
            must(http('/v1/models')=='401','guest model list')
            for path in ('/v1/chat/completions','/v1/messages','/v1/responses'):
                must(http(path,post=True)=='401','guest compute '+path)
        if sub in ('work','api'):
            must(http('/__compute/course',post=True)=='404','private classroom model callback')
        if sub=='work':
            must('算力中心 · EDone Team Space' in http('/compute',True),'compute workspace')
            must(http('/api/compute')=='401' and http('/api/compute/admin')=='401','private compute console')
            must(http('/compute/flows')=='303','compute diagram requires a session')
        if sub=='courses':must(http('/') in ('302','303'),'course authentication')
        elif sub=='static':must(http('/api/me')=='404','static routing')
        else:
            must(http('/api/me')=='401','guest account')
            must(http('/files/bridge/edone')=='401','guest download')
    must(json.loads(quiet("curl","-fsS","--noproxy","*","http://127.0.0.1:8721/healthz"))["ok"],'ranker')
    return dict(sites=len(SITES),expiry=expiry,services=len(SERVICES),pinned=len(PINNED),frontend=assets)

@contextlib.contextmanager
def reader(root):
    with contextlib.closing(sqlite3.connect((root/'state/edone.sqlite').as_uri()+'?mode=ro',uri=True,timeout=20)) as db:
        db.row_factory=sqlite3.Row
        db.execute("ATTACH DATABASE ? AS kb",((root/'knowledge/catalog.sqlite').as_uri()+'?mode=ro&immutable=1',))
        db.execute('PRAGMA query_only=ON')
        for alias in ('main','kb'):
            must(db.execute("PRAGMA "+alias+".quick_check").fetchone()[0]=='ok','SQLite integrity '+alias)
            must(not db.execute('PRAGMA '+alias+'.foreign_key_check').fetchone(),'SQLite references '+alias)
        db.execute("BEGIN")
        yield db

def check_docs(db,root,full,staging):
    evidence=root/'evidence'
    idx=root/'knowledge/index'
    catalog=json.loads((evidence/'catalog.json').read_text())
    docs={r['id']:dict(r) for r in db.execute('SELECT * FROM kb.docs')}
    must(docs and len(docs)==len(catalog),'inventory')
    seen=set()
    missing=present=total=words=images=thumbs=0
    for src in catalog:
        key,h=src["id"],src["sha"]
        must(re.fullmatch(r"[A-Za-z0-9_-]+",key) and re.fullmatch("[0-9a-f]{64}",h),'source naming')
        r=docs[key]
        must(all(src[k]==r[k] for k in ('sha','size','restricted','name','format')),'source catalog drift')
        must(r['category'] in ("案例","课程","方法论"),'category')
        path=idx/r['category']/(key+'.md')
        must(path.is_file() and not path.is_symlink(),'missing knowledge entry')
        actual=path.read_text(encoding="utf8")
        must(r['name'] in actual and key in actual,'provenance')
        if r['restricted']:must(not r['chars'] and not r['sections'] and not r['excerpt'] and '## ' not in actual,'restricted text')
        if r['quality']=='图像说明':images+=1
        if r['thumb']:
            with (evidence/'thumb'/(h+'.webp')).open('rb') as f:must(f.read(12)[8:]==b'WEBP','preview format')
            thumbs+=1
        if r['original_format']=='adoc':
            from server.knowledge import office_export
            info=office_export(r)
            must(info and sha(root/'office'/(key+'.docx'))==info['sha256'],'Word hash')
            words+=1
        raw=root/'blobs'/h[:2]/h
        if not raw.is_file():
            missing+=1
            continue
        must(raw.stat().st_size==r['size'] and not raw.is_symlink(),'blob size')
        if h not in seen:
            if full:must(sha(raw)==h,'blob hash')
            seen.add(h)
            total+=r['size']
        present+=1
    must(staging or not missing,'originals pending')
    stats=json.loads(db.execute("SELECT v FROM kb.build WHERE k='stats'").fetchone()[0])
    must(len(docs)==stats['sources'] and len({v['sha'] for v in docs.values()})==stats['unique'],'source totals')
    if not missing:must(total==stats['unique_bytes'],'unique bytes')
    case_count,featured=db.execute("SELECT count(*),sum(featured!='') FROM kb.cases").fetchone()
    must(case_count==stats['cases'] and not db.execute("SELECT 1 FROM kb.cases c LEFT JOIN kb.docs d ON d.id=c.source_id WHERE d.id IS NULL OR d.restricted=1").fetchone(),"case sources")
    return dict(records=len(docs),present=present,missing=missing,unique=len(seen),bytes=total,hash_checked=full,
                word=words,visuals=images,thumbnails=thumbs,cases=case_count,featured=featured,quality=dict(db.execute('SELECT quality,count(*) FROM kb.docs GROUP BY quality')))

def content_checks(args):
    must(os.geteuid()!=0,'use the application account')
    sys.path.insert(0,str(APP))
    from server import app,abilities,skillpack,minutes,handoffs,knowledge
    from server import core as C
    must(C.ROOT==DATA,'EDONE_ROOT must reference the installation')
    with reader(DATA) as db:
        summary=check_docs(db,DATA,args.full,args.staging)
        c=C.Context(db,dict(id='local-integrity-check',role='member',active=1,name='隔离检查'))
        packages=abilities.imported(c)
        for r in packages:
            raw=abilities.skill_zip(r)
            m=skillpack.manifest(skillpack.read_package(raw,'verify.zip'))
            must(m==r['meta'],'Skill manifest')
        summary['skills']=len(packages)
        summary['tools']=len(C.TOOLS)
        summary['course_tools']=sum(name.startswith('course.') for name in C.TOOLS)
        summary['projects']=C.scalar(db,"SELECT count(*) FROM projects")
        summary['items']=dict(db.execute('SELECT kind,count(*) FROM project_items GROUP BY kind'))
        summary['minutes']=C.scalar(db,'SELECT count(*) FROM minutes WHERE active=1')
        for m in C.rows(db,'SELECT * FROM minutes WHERE active=1'):
            r=handoffs.revision(c,m['id'],m['version'])
            must(handoffs.open_text(m['id'],r)==minutes.serialize(minutes.load_minutes(m)),'dual publication mismatch')
        must(not C.scalar(db,"SELECT count(*) FROM index_queue"),'index work pending')
        beat=C.parsed(C.scalar(db,"SELECT val FROM markers WHERE name='worker'"))
        must(beat and beat.get('ok') and time.time()-beat['time']<65,'workflow heartbeat')
        path=DATA/'knowledge/index'
        sag=json.loads(quiet(OPT/'bin/sag','check','--json',cwd=path))
        must(sag['coverage']=='included' and sag['index_ready'] and sag['indexed_files']==summary['records']+summary['minutes'],'SAG mismatch')
        summary['sag_files']=sag['indexed_files']
        query=db.execute("SELECT name FROM kb.docs WHERE restricted=0 ORDER BY id LIMIT 1").fetchone()
        if query:
            for mode in (['fast','deep'] if args.deep else ['fast']):
                res=knowledge.search(c,query[0][:72],mode,None,4)
                must(mode in res['engine'] and res['items'],'SAG '+mode)
                summary[mode+'_ms']=res['elapsed_ms']
        return summary

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reader',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--staging',action='store_true',help='report incomplete originals during a transfer')
    parser.add_argument('--full',action='store_true',help='hash every original')
    parser.add_argument('--deep',action='store_true',help='exercise the local reranker')
    args=parser.parse_args()
    if args.reader:
        print(json.dumps(content_checks(args),ensure_ascii=False))
        return
    host=host_checks()
    command=['runuser','-u','edone','--','env','-i','PATH=/usr/bin:/bin','LANG=C.UTF-8','HOME=/srv/edone/home','EDONE_ROOT=/srv/edone','SAG_DATA_DIR=/srv/edone/sagdata',
             OPT/'runtime/bin/python','-B',Path(__file__).resolve(),'--reader',*sys.argv[1:]]
    p=subprocess.run(command,cwd=APP,timeout=1100,stdout=subprocess.PIPE)
    if p.returncode:raise Failure('content verification failed')
    report=dict(status='pass',time=int(time.time()),host=host,content=json.loads(p.stdout))
    if report['content']['missing']:report['status']='incomplete'
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':
    try:main()
    except Failure as error:raise SystemExit(str(error)) from None
    except Exception as error:raise SystemExit('Unexpected '+type(error).__name__+' during verification') from None
