"""Rebuild the existing knowledge snapshot from verified evidence, with an optional atomic switch.

Run under the edone service account with HOME, EDONE_ROOT and SAG_DATA_DIR set.
A change of source files, visibility, case count or imported packages requires
a reviewed migration and is intentionally outside this in-place operation.
"""
import argparse, contextlib, fcntl, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pipeline import catalog

def readonly(path):
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    return contextlib.closing(db)

def signature(path):
    with readonly(path) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError("unhealthy catalog")
        return dict(sources=db.execute("SELECT id,sha,size,restricted FROM docs ORDER BY id").fetchall(),
            skills=db.execute('SELECT id FROM imported_skills ORDER BY id').fetchall(),
            cases=db.execute('SELECT id,source_id FROM cases ORDER BY id').fetchall())

def replace_file(source,target):
    target.parent.mkdir(mode=0o700,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as f:
        with source.open("rb") as stream:shutil.copyfileobj(stream,f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,target)

def index(path):
    sag=Path(os.environ.get('EDONE_BIN','/opt/edone/bin'))/'sag'
    env=dict(PATH="/usr/bin:/bin",HOME=os.environ["HOME"],SAG_DATA_DIR=os.environ['SAG_DATA_DIR'],LANG="C.UTF-8")
    def invoke(*args):
        proc=subprocess.run([sag,*args,'--json'],cwd=path,env=env,capture_output=True,timeout=220,check=True)
        return json.loads(proc.stdout)
    invoke('add',str(path),'--types','md','--timeout','180')
    state=invoke('check')
    if not state['index_ready'] or state['coverage']!='included':raise RuntimeError("index not ready")
    print("ready",state['indexed_files'])

def build(root,apply=False):
    live=root/'knowledge'
    current=live/'catalog.sqlite'
    expected=signature(current)
    with tempfile.TemporaryDirectory(dir=live,prefix='.prepare-') as tmp:
        work=Path(tmp)
        catalog.compile(root/'evidence',work)
        proposed=work/'catalog.sqlite'
        if signature(proposed)!=expected:raise ValueError('inventory or access changed; no files installed')
        files={p.relative_to(work) for p in (work/'index').glob('*/*.md')}
        old={p.relative_to(live) for p in (live/'index').glob('*/*.md') if p.parent.name in ('案例','课程','方法论')}
        if files!=old or len(files)!=len(expected['sources']):raise ValueError('index layout changed; no files installed')
        changes=sorted(p for p in files if (live/p).read_bytes()!=(work/p).read_bytes())
        print('index changes',len(changes),'apply',apply,flush=True)
        if not apply:return
        if not os.environ.get("SAG_DATA_DIR"):raise ValueError("set SAG_DATA_DIR")
        saved=live/'revisions'/str(time.time_ns())
        saved.mkdir(mode=0o700,parents=True)
        changed=[]
        try:
            for item in [*changes,Path('catalog.sqlite')]:
                (saved/item).parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(live/item,saved/item)
                replace_file(work/item,live/item)
                changed.append(item)
            index(live/'index')
        except BaseException:
            for item in reversed(changed):replace_file(saved/item,live/item)
            if changed:index(live/'index')
            raise
        print('prior version',saved.name)

if __name__=='__main__':
    if not __debug__ or os.geteuid()==0:raise SystemExit('use the edone account without -O')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    os.umask(0o077)
    root=Path(os.environ['EDONE_ROOT']).resolve()
    with (root/'knowledge'/'.rebuild.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        build(root,args.apply)
