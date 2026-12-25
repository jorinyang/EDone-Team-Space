"""Private same-host recovery sets. No live file is overwritten or removed.

Take an online, consistent SQLite snapshot and copy immutable user revisions,
course files, evidence, indexes, public sites and the two app configuration
files. Refuse non-regular files and detect concurrent course changes. Run
during a quiet interval. --originals also maintains an independent physical
copy of every original by SHA-256. --drill validates and rehearses a restore
in a new directory. It never replaces the live databases.
"""
from __future__ import annotations
import argparse, contextlib, datetime, hashlib, json, os, re, secrets, shutil, sqlite3, stat, sys, tempfile, time
from pathlib import Path

BASE=Path('/var/backups/edone')
ROOT=Path('/srv/edone')
CONFIG=Path('/etc/edone')
DBS=('state/edone.sqlite','sagdata/sag.sqlite','knowledge/catalog.sqlite')
TRANSIENT=("logins","auth_states","homework_tickets","dedup")
class Invalid(Exception):pass
def check(condition,label):
    if not condition:raise Invalid(label)

def hash_file(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def directory(path):
    check(not path.is_symlink() and path.is_dir(),'invalid directory')

def safe_child(parent,rel):
    key=Path(rel)
    check(not key.is_absolute() and key.parts and not set(key.parts)&{'.','..'},'invalid relative path')
    current=parent
    directory(current)
    for x in key.parts[:-1]:
        current=current/x
        directory(current)
    p=parent/key
    check(not p.is_symlink() and p.is_file(),'invalid file')
    return p

def copy_regular(source,dest):
    dest.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
    desc=os.open(source,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    with os.fdopen(desc,'rb') as src:
        before=os.fstat(desc)
        check(stat.S_ISREG(before.st_mode),'non-regular input')
        with dest.open('xb') as out:
            shutil.copyfileobj(src,out,1024*1024)
            out.flush()
            os.fsync(out.fileno())
        after=os.fstat(desc)
        check((before.st_mtime_ns,before.st_size)==(after.st_mtime_ns,after.st_size),'input changed during backup')
        check(dest.stat().st_size==before.st_size,'incomplete file copy')

def inventory(folder,exclude=()):
    directory(folder)
    files={}
    for path in folder.rglob('*'):
        check(not path.is_symlink(),'symlink in source')
        if path.is_dir():continue
        relative=path.relative_to(folder).as_posix()
        if relative in exclude or path.name.endswith('.writing'):continue
        st=path.stat()
        check(stat.S_ISREG(st.st_mode),'special file in source')
        files[relative]=(st.st_size,st.st_mtime_ns)
    return files

def mirror(source,destination,exclude=(),stable=False):
    files=inventory(source,exclude)
    destination.mkdir(mode=0o700,parents=True,exist_ok=True)
    for rel in files:copy_regular(safe_child(source,rel),destination/rel)
    if stable:check(files==inventory(source,exclude),'course or index changed, retry in a quiet interval')
    return files

def validate_db(path):
    uri=path.resolve().as_uri()+'?mode=ro&immutable=1'
    with contextlib.closing(sqlite3.connect(uri,uri=True)) as db:
        check(db.execute("PRAGMA integrity_check").fetchone()[0]=='ok','database check')
        check(not db.execute("PRAGMA foreign_key_check").fetchone(),'invalid database references')

def snapshot_db(src,target,application=False):
    check(src.is_file() and not src.is_symlink(),'database missing')
    target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with contextlib.closing(sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True,timeout=15)) as db:
        with contextlib.closing(sqlite3.connect(target)) as dest:
            db.backup(dest,pages=1500,sleep=.12)
            dest.execute('PRAGMA journal_mode=DELETE')
            if application:
                dest.execute('PRAGMA secure_delete=ON')
                for table in TRANSIENT:dest.execute("DELETE FROM "+table)
                dest.commit()
    validate_db(target)

def references(folder):
    state=folder/'state'
    with contextlib.closing(sqlite3.connect((state/'edone.sqlite').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        for sid,v,h in db.execute("SELECT session,version,sha FROM revisions"):
            path=safe_child(state,f"handoffs/{sid}/v{v}-{h}.md")
            check(hash_file(path)==h,'handoff mismatch')
            if sid.startswith('m_'):safe_child(state,f"minutes/{sid}/v{v}.json")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='materials'").fetchone():
            for sid,h in db.execute("SELECT session,sha FROM materials"):
                check(hash_file(safe_child(state,f"handoffs/{sid}/asset-{h}"))==h,'material mismatch')
        for mid,uid,v,h in db.execute("SELECT id,owner,version,sha FROM memories"):
            check(hash_file(safe_child(state,f"memory/{uid}/{mid}/v{v}-{h}.md"))==h,'memory mismatch')
        for sid, in db.execute("SELECT id FROM skills"):
            safe_child(state,f"skills/{sid}.zip")
        for name in TRANSIENT:check(not db.execute('SELECT 1 FROM '+name+' LIMIT 1').fetchone(),'auth cache included')

def copy_blobs(root,bank,catalog):
    bank.mkdir(mode=0o700,exist_ok=True)
    directory(bank)
    blobs={f['sha']:f['size'] for f in json.loads(catalog.read_text(encoding='utf8'))}
    required=sum(n for h,n in blobs.items() if not (bank/h[:2]/h).exists())
    check(shutil.disk_usage(bank).free>required+(5<<30),'insufficient space')
    for h,size in sorted(blobs.items()):
        check(re.fullmatch(r'[0-9a-f]{64}',h),'blob name')
        source=safe_child(root/'blobs',h[:2]+'/'+h)
        check(source.stat().st_size==size,'blob size')
        dest=bank/h[:2]/h
        dest.parent.mkdir(mode=0o700,exist_ok=True)
        directory(dest.parent)
        if not dest.exists():
            tmp=dest.with_suffix('.'+secrets.token_hex(10))
            try:
                copy_regular(source,tmp)
                check(hash_file(tmp)==h,'copied blob hash')
                os.replace(tmp,dest)
            finally:tmp.unlink(missing_ok=True)
        else:
            check(not dest.is_symlink() and hash_file(dest)==h,'saved blob mismatch')
        check(not dest.samefile(source),'backup must be a separate file')
    return blobs

def create(root,vault,config,originals=False):
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+secrets.token_hex(3)
    final=vault/stamp
    check(not final.exists(),'time collision')
    with tempfile.TemporaryDirectory(dir=vault,prefix='.building-') as tmp:
        stage=Path(tmp)/'set'
        stage.mkdir(mode=0o700)
        for rel in DBS:snapshot_db(safe_child(root,rel),stage/rel,rel==DBS[0])
        omit={f'edone.sqlite{suffix}' for suffix in ('','-shm','-wal','-journal')}
        # The independent provider encryption key must not accompany its ciphertext.
        omit.add('compute-direct.key')
        mirror(root/'state',stage/'state',omit)
        for d in ('courses','public','evidence','office','knowledge/index'):
            mirror(root/d,stage/d,stable=True)
        copy_regular(safe_child(root,'ingestion.json'),stage/'ingestion.json')
        for name in ('ding.env','bridge.env'):
            copy_regular(safe_child(config,name),stage/'configuration'/name)
        references(stage)
        blobs=copy_blobs(root,vault/'originals',stage/'evidence/catalog.json') if originals else {}
        files={n:hash_file(stage/n) for n in inventory(stage)}
        directories=[p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_dir()]
        manifest=dict(id=stamp,version=1,files=files,dirs=sorted(directories),originals=blobs,created=int(time.time()))
        path=stage/'manifest.json'
        path.write_text(json.dumps(manifest,sort_keys=True,ensure_ascii=False),encoding='utf8')
        proof=hash_file(path)
        (stage/'manifest.sha256').write_text(proof+'\n',encoding='ascii')
        os.replace(stage,final)
    return dict(id=stamp,files=len(files),originals=len(blobs),sha256=proof)

def validate(vault,sid,check_blobs=True):
    check(re.fullmatch(r'\d{8}T\d{6}Z-[a-f0-9]{6}',sid),'snapshot id')
    source=vault/sid
    manifest=safe_child(source,'manifest.json')
    expected=safe_child(source,'manifest.sha256').read_text().strip()
    check(hash_file(manifest)==expected,'manifest mismatch')
    spec=json.loads(manifest.read_text(encoding='utf8'))
    check(spec.get("id")==sid and spec.get('version')==1,'unsupported version')
    for k in spec['dirs']:
        check(not Path(k).is_absolute() and '..' not in Path(k).parts,'invalid directory name')
        directory(source/k)
    for name,h in spec['files'].items():check(hash_file(safe_child(source,name))==h,'snapshot checksum')
    if check_blobs:
        for h,size in spec['originals'].items():
            check(re.fullmatch('[a-f0-9]{64}',h),'invalid digest')
            f=safe_child(vault/'originals',h[:2]+'/'+h)
            check(f.stat().st_size==size and hash_file(f)==h,'backup originals check')
    for rel in DBS:validate_db(source/rel)
    references(source)
    return spec

def rehearse(vault,sid,keep=False):
    spec=validate(vault,sid)
    with tempfile.TemporaryDirectory(dir=vault,prefix='.restore-') as tmp:
        root=Path(tmp)/'restored'
        root.mkdir(mode=0o700)
        for directory_name in spec['dirs']:(root/directory_name).mkdir(mode=0o700,parents=True,exist_ok=True)
        for filename,h in spec['files'].items():
            dest=root/filename
            copy_regular(safe_child(vault/sid,filename),dest)
            check(hash_file(dest)==h,'restore checksum mismatch')
        # Never replay agent operations or reactivate credentials during recovery.
        with contextlib.closing(sqlite3.connect(root/DBS[0])) as app:
            app.execute("UPDATE tokens SET revoked=? WHERE revoked IS NULL",(int(time.time()),))
            # A recovery set can predate both a key revocation and a quota
            # change. Do not re-open spending until an operator reconciles it.
            tables={r[0] for r in app.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "compute_keys" in tables:
                app.execute("UPDATE compute_keys SET revoked=? WHERE revoked IS NULL",(int(time.time()),))
            if "compute_policies" in tables:
                app.execute("UPDATE compute_policies SET enabled=0,revision=revision+1 WHERE id='team'")
            if "compute_calls" in tables:
                app.execute("""UPDATE compute_calls SET finished=?,state='interrupted',estimated=1,code=504
                               WHERE finished IS NULL""",(int(time.time()),))
            app.execute("UPDATE workflows SET enabled=0")
            app.execute("UPDATE runs SET status='stopped' WHERE status IN ('queued','running','waiting','review')")
            app.execute("DELETE FROM markers WHERE name IN ('worker','minute-indexed','index-health')")
            app.execute("INSERT OR REPLACE INTO index_queue SELECT id,version,active,?,0 FROM minutes",(int(time.time()),))
            app.commit()
        for p in DBS:validate_db(root/p)
        references(root)
        if keep:
            target=vault/('restore-'+sid+'-'+secrets.token_hex(3))
            os.replace(root,target)
        return dict(id=sid,files=len(spec['files']),originals_checked=len(spec['originals']),
                    prepared=target.name if keep else False,drill='ok')

def main():
    if os.name!='posix' or os.geteuid()!=0:raise SystemExit('run as root on the ECS host')
    import fcntl
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--originals',action='store_true')
    group.add_argument('--drill',metavar='SNAPSHOT')
    group.add_argument('--prepare',metavar='SNAPSHOT')
    args=parser.parse_args()
    os.umask(0o077)
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    directory(BASE)
    check(BASE.stat().st_uid==0 and not (BASE.stat().st_mode&0o077),'backup directory permissions')
    with (BASE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        result=rehearse(BASE,args.prepare or args.drill,bool(args.prepare)) if args.prepare or args.drill else create(ROOT,BASE,CONFIG,args.originals)
    print(json.dumps(result))

if __name__=='__main__':
    try:main()
    except Invalid as exc:raise SystemExit(str(exc)) from None
    except Exception as exc:raise SystemExit("recovery operation failed: "+type(exc).__name__) from None
