"""Build and verify reviewed EDone source on the ECS host; optionally switch or roll back.

Usage: python3 -B deployment/release.py --archive FILE.tgz --sha256 SHA
       python3 -B deployment/release.py --install BUILD_ID
       python3 -B deployment/release.py --rollback BUILD_ID
The installation uses stable paths and Linux renameat2. It never deploys
configuration, credentials or data. Back up before any schema change.
"""
from __future__ import annotations
import argparse, contextlib, hashlib, json, os, re, shutil, stat, subprocess, sys, tarfile, tempfile, time
from pathlib import Path
try:from .static_site import activate
except ImportError:from static_site import activate

ROOT=Path('/opt/edone')
LIVE={'app':ROOT/'app','site':ROOT/'site','yscot':ROOT/'vendor/yscot'}
RELEASES=ROOT/'releases'
PYTHON=ROOT/'runtime/bin/python'
SERVICES=['edone-web','edone-worker','edone-rank','edone-courses']
ID=r'build-[a-f0-9]{12}-[a-zA-Z0-9_-]{8}'
class BadBuild(Exception):pass
def check(x,msg):
    if not x:raise BadBuild(msg)
def file_sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,"sha256").hexdigest()
def checked_dir(path):
    check(path.is_dir() and path.resolve()==path and path.stat().st_uid==0 and not path.stat().st_mode&0o022,'unsafe release directory')

def unpack(archive,out,digest):
    check(re.fullmatch('[a-f0-9]{64}',digest) and file_sha(archive)==digest,'unverified archive')
    paths=set()
    total=0
    with tarfile.open(archive,'r:gz') as tar:
        for info in tar:
            key=Path(info.name)
            check(info.isdir() or info.isfile(),'archive must not contain links or devices')
            check(not key.is_absolute() and key.parts and '..' not in key.parts,'unexpected archive path')
            check(not set(key.parts)&{'.git','node_modules','dist','.private','__pycache__','.venv','.pytest_cache'},'not a source-only archive')
            check(not any(k.startswith('.env') for k in key.parts) and not key.name.endswith(('.pem','.key','.db','.sqlite','.log','.pyc')),'private file')
            check(key not in paths,'duplicate path')
            paths.add(key)
            total+=info.size
            check(len(paths)<=10000 and total<150_000_000,'archive limits')
            if info.isdir():continue
            target=out/key
            target.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
            with tar.extractfile(info) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst)
            target.chmod(0o644)
    for required in ('web/package-lock.json','web/index.html','deployment/yscot.py','server/app.py','bridge/edone_bridge.py','tests/conftest.py'):
        check((out/required).is_file(),'incomplete release')

def fingerprint(root):
    h=hashlib.sha256()
    for f in sorted(root.rglob('*')):
        check(not f.is_symlink(),'untrusted link in a release')
        if f.is_dir():continue
        check(stat.S_ISREG(f.stat().st_mode),'invalid release member')
        h.update(f.relative_to(root).as_posix().encode()+b'\0'+file_sha(f).encode()+b'\0')
    return h.hexdigest()
def save_record(folder,data):
    path=folder/'manifest.partial'
    path.write_text(json.dumps(data,sort_keys=True,indent=2),encoding='utf8')
    os.replace(path,folder/'manifest.json')

def config_check(app):
    for name in SERVICES+['edone-sag']:
        unit=name+'.service'
        check(file_sha(app/'deployment'/unit)==file_sha(Path('/etc/systemd/system')/unit),'unit change requires separate review')
    check(file_sha(app/'deployment/edone.nginx')==file_sha(Path('/etc/nginx/sites-enabled/edone')),'nginx change requires separate review')

def build(source,digest,offline,staging):
    check(re.fullmatch('[0-9a-f]{64}',digest),'invalid digest')
    check(source.is_file() and not source.is_symlink() and not source.stat().st_mode&0o022 and source.stat().st_uid==0,'expected a root-owned archive')
    folder=Path(tempfile.mkdtemp(prefix='build-'+digest[:12]+'-',dir=RELEASES))
    folder.chmod(0o755)
    check(re.fullmatch(ID,folder.name),'unexpected build location')
    app=folder/'app'
    unpack(source,app,digest)
    config_check(app)
    site=folder/'site'
    upstream=folder/'yscot'
    record=dict(archive=digest,id=folder.name,status='building',created=int(time.time()),staging=staging)
    save_record(folder,record)
    log=folder/'build.log'
    log.touch(mode=0o600)
    print('building',folder.name,flush=True)
    def run(cwd,*command,**env):
        args=['runuser','-u','edone-build','--','env','-i','HOME=/var/lib/edone-build','LANG=C.UTF-8',
              'PATH=/usr/bin:/bin','PYTEST_DISABLE_PLUGIN_AUTOLOAD=1',*[k+'='+v for k,v in env.items()],*command]
        with log.open('ab') as stream:
            result=subprocess.run(args,cwd=cwd,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT,timeout=720)
            check(result.returncode==0,'build step failed; check '+str(log))
    with tempfile.TemporaryDirectory(dir=folder,prefix='scratch-') as d:
        scratch=Path(d)
        scratch.chmod(0o755)
        web=scratch/'web'
        course=scratch/'yscot'
        course.mkdir()
        shutil.copytree(app/'web',web)
        for p in (web,course):shutil.chown(p,user='edone-build',group='edone-build')
        npm=['npm','ci','--no-fund','--no-audit','--ignore-scripts','--fetch-retries=2']
        run(web,*npm,'--offline' if offline else '--prefer-offline')
        run(web,'npm','run','build')
        run(web,'npm','test')
        if (app/'deployment/tool_reference.py').exists():
            run(app,PYTHON,'-B','deployment/tool_reference.py','--check')
        if (app/'deployment/measure_discovery.py').exists():
            run(app,PYTHON,'-B','deployment/measure_discovery.py')
        run(app,PYTHON,'-B','deployment/yscot.py',ROOT/'vendor/yscot-84989be.tar.gz',course)
        run(app,PYTHON,'-B','-m','pytest','-q','-p','no:cacheprovider','--disable-warnings','--tb=short',EDONE_COURSE_TEST_DIR=str(course/'templates'))
        # The service accounts run root-owned artifacts, never the npm workspace.
        for src,dest in ((web/'dist',site),(course,upstream)):
            expected=fingerprint(src)
            shutil.copytree(src,dest,symlinks=True,copy_function=shutil.copyfile)
            check(expected==fingerprint(dest),'changes during stage copy')
            for f in (dest,*dest.rglob('*')):f.chmod(0o755 if f.is_dir() else 0o644)
    # Keep hashed chunks available to clients that loaded the previous entry.
    old=LIVE['site']/'assets'
    for asset in old.glob('*'):
        if asset.is_file() and not asset.is_symlink() and asset.suffix in ('.js','.css') and not (site/'assets'/asset.name).exists():
            shutil.copyfile(asset,site/'assets'/asset.name)
    record.update(status="verified",files={k:fingerprint(folder/k) for k in LIVE})
    save_record(folder,record)
    return record

def health(staging=False):
    subprocess.run(['systemctl','restart',*SERVICES],check=True,timeout=120)
    for _ in range(45):
        if subprocess.run(['curl','--noproxy','*','-fsS','--max-time','2','--resolve','work.team.example.test:443:127.0.0.1','https://work.team.example.test/healthz'],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0:break
        time.sleep(1)
    else:raise BadBuild('web did not start')
    for _ in range(4):
        cmd=[PYTHON,'-B',LIVE['app']/'deployment/verify.py']+(['--staging'] if staging else [])
        result=subprocess.run(cmd,timeout=155,cwd=LIVE['app'],capture_output=True)
        if result.returncode==0:return json.loads(result.stdout)['status']
        time.sleep(3)
    raise BadBuild('post-deploy health check failed')

def exchange(pairs,verify):
    done=[]
    try:
        for candidate,live in pairs:
            activate(candidate,live,True)
            done.append((candidate,live))
        return verify()
    except BaseException:
        for candidate,live in reversed(done):activate(candidate,live,True)
        raise

def switch(sid,rollback=False):
    check(re.fullmatch(ID,sid),"invalid build id")
    folder=RELEASES/sid
    checked_dir(folder)
    record=json.loads((folder/'manifest.json').read_text())
    pointer=RELEASES/'current'
    previous=pointer.read_text().strip() if pointer.is_file() else 'initial'
    check(record['id']==sid and record['status']==('active' if rollback else 'verified'),'release state mismatch')
    if rollback:check(previous==sid,'not the current release')
    config_check(folder/'app')
    for k,live in LIVE.items():
        checked_dir(live)
        checked_dir(folder/k)
        check(fingerprint(folder/k)==record["files"][k],"staging integrity check failed")
    # A legacy installation can carry node_modules symlinks. Only archive
    # the reviewed code tree, not a package cache, in a rollback slot.
    if (LIVE['app']/'web/node_modules').exists():
        raise BadBuild('move the legacy frontend build directory out of the live tree before switching')
    old={k:fingerprint(live) for k,live in LIVE.items()}
    try:
        status=exchange([(folder/k,dest) for k,dest in LIVE.items()],lambda:health(record.get('staging',False)))
    except BaseException:
        health(True)
        raise
    if not rollback:record['previous']=previous
    record.update(status='rolled-back' if rollback else 'active',changed=int(time.time()),files=old)
    save_record(folder,record)
    tmp=RELEASES/'current.new'
    tmp.write_text(record['previous'] if rollback else sid)
    os.replace(tmp,pointer)
    return dict(release=sid,status=record['status'],verification=status)

def main():
    import fcntl
    check(os.geteuid()==0 and sys.platform=='linux','run as ECS root')
    os.umask(0o022)
    checked_dir(ROOT)
    checked_dir(RELEASES)
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--archive',type=Path)
    mode.add_argument('--install')
    mode.add_argument('--rollback')
    p.add_argument('--sha256')
    p.add_argument('--offline',action='store_true',help="use the build account's npm cache only")
    p.add_argument('--staging',action='store_true',help='accept files still in transit during verification')
    opt=p.parse_args()
    with (RELEASES/'deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if opt.archive:
            check(opt.sha256,'provide the reviewed source SHA-256')
            result=build(opt.archive,opt.sha256,opt.offline,opt.staging)
        else:result=switch(opt.install or opt.rollback,bool(opt.rollback))
    print(json.dumps(result))
if __name__=='__main__':
    try:main()
    except BadBuild as exc:raise SystemExit(str(exc)) from None
