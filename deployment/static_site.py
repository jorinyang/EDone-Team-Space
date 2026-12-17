"""Publish an explicitly approved static site, or inspect a build without publishing.

Run from a trusted release account on the ECS, outside a web request. This program
copies ordinary files, never runs a build, accepts no archive, and never reads
the authentication settings of the internal application.
"""
import argparse,ctypes,hashlib,json,os,re,shutil,stat,sys,tempfile
from pathlib import Path

ROOT=Path("/srv/edone")
VALID=re.compile("[a-z0-9][a-z0-9-]{0,47}")
WEB=set("html css js mjs json webmanifest webp png jpg jpeg gif avif ico svg woff woff2 ttf otf wasm mp4 webm mp3 wav vtt".split())
TEXT=set("html css js mjs json webmanifest svg vtt".split())
SPA="edone-spa.html"
DENY=re.compile(rb"(?i)(?:\bLTAI[A-Za-z0-9]{15,}|\bed_[a-zA-Z0-9_-]{43}\b|sk-(?:proj-)?[A-Za-z0-9_-]{23,}|-----BEGIN [A-Z ]*PRIVATE KEY|(?:appsecret|accesskeysecret|bearer|password|api[_-]?key|token)[\"']?\s*[:= ]\s*['\"]?[a-z0-9/+_.-]{20,}|(?:x-oss-signature|x-amz-signature|access_token|signature)=[^&\s]{8,})")
def check(condition,message):
    if not condition:raise ValueError(message)
def hash_bytes(b):return hashlib.sha256(b).hexdigest()
def serialize(d):return json.dumps(d,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def source_files(path):
    check(not path.is_symlink(),"来源不得为符号链接")
    if path.is_file():
        check(path.suffix.lower()=='.html',"单文件仅接受 HTML")
        yield path,'index.html'
        return
    check(path.is_dir(),"请选择构建产物目录或单个 HTML 文件")
    for p in sorted(path.rglob('*')):
        rel=p.relative_to(path)
        check(not p.is_symlink() and not any(s.startswith('.') or s.lower() in (
            'node_modules','__pycache__','credentials.json','secrets.json','token.json','config.local.json') for s in rel.parts),"含链接、隐藏文件、依赖或敏感配置")
        check(len(rel.parts)<=16 and len(str(rel))<512 and not re.search(r'[\x00-\x1f\\?#%\x7f]',rel.as_posix()),"路径过长或包含特殊字符")
        if p.is_dir():continue
        yield p,rel.as_posix()

def stage(source,target,spa):
    target.mkdir(mode=0o755)
    files={};used=0
    for p,name in source_files(source):
        ext=Path(name).suffix[1:].lower()
        check(ext in WEB and name.lower()!=SPA,"仅接收网页所需静态文件，请移除源码映射和额外文件")
        info=p.lstat()
        check(stat.S_ISREG(info.st_mode) and info.st_nlink==1,"不接受链接或设备文件")
        check(len(files)<5000 and 0<=info.st_size<=100*2**20,"单文件上限 100 MiB，每个站点最多 5000 份文件")
        used+=info.st_size
        check(used<=512*2**20,"总大小超过 512 MiB")
        with os.fdopen(os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0)),'rb') as fp:
            check(os.path.samestat(os.fstat(fp.fileno()),info),"构建产物已变化")
            raw=fp.read(info.st_size+1)
        check(len(raw)==info.st_size,"构建产物正在变化")
        if ext in TEXT:
            check(not DENY.search(raw),"疑似包含密钥或临时签名地址，已停止")
            raw.decode('utf-8')
        dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as fp:fp.write(raw)
        files[name]=dict(bytes=len(raw),sha256=hash_bytes(raw))
    check('index.html' in files and files['index.html']['bytes']>0,"缺少顶层 index.html")
    if spa:
        shutil.copyfile(target/'index.html',target/SPA)
        files[SPA]=files['index.html']
    return dict(files=files,spa=bool(spa))
def verify(folder,manifest):
    expected=manifest['files']
    seen=set()
    for p in folder.rglob('*'):
        check(not p.is_symlink(),"归档含链接")
        if p.is_dir():continue
        rel=p.relative_to(folder).as_posix()
        check(rel in expected and p.is_file() and p.stat().st_nlink==1 and p.stat().st_size==expected[rel]['bytes']
            and hash_bytes(p.read_bytes())==expected[rel]['sha256'],"发布文件校验失败")
        seen.add(rel)
    check(seen==set(expected) and 'index.html' in seen,"发布文件不完整")

def activate(folder,destination,approved):
    if not destination.exists():
        os.rename(folder,destination);return
    check(destination.is_dir() and not destination.is_symlink() and approved,"同名目录未经此发布工具管理，已保留")
    libc=ctypes.CDLL(None,use_errno=True)
    fn=libc.renameat2
    fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    if fn(-100,os.fsencode(folder),-100,os.fsencode(destination),2)!=0:
        raise OSError(ctypes.get_errno(),"无法原子交换目录，请检查目录是否在同一文件系统")

def deploy(base,slug,source=None,spa=False,rollback=None):
    import fcntl
    check(bool(VALID.fullmatch(slug)),"站点名仅使用小写英文、数字和短横线")
    sites=base/'public'/'sites'
    check(sites.is_dir() and sites.resolve()==sites and not sites.stat().st_mode&0o022,"站点根目录不受信任")
    vault=base/'site-releases'/slug
    vault.mkdir(mode=0o700,parents=True,exist_ok=True)
    check(vault.resolve()==vault and not vault.stat().st_mode&0o077,"版本目录需为私有目录")
    with (vault/'lock').open('a') as lock,tempfile.TemporaryDirectory(dir=vault,prefix='incoming-') as scratch:
        fcntl.flock(lock,fcntl.LOCK_EX)
        root=Path(scratch)
        if rollback:
            check(re.fullmatch('[0-9a-f]{64}',rollback),'请提供完整发布编号')
            release=rollback
        else:
            check(source is not None and not vault.is_relative_to(source.resolve()),"请提供独立构建目录")
            bundle=root/'bundle';bundle.mkdir()
            manifest=stage(source,bundle/'site',spa)
            data=serialize(manifest)
            (bundle/'manifest.json').write_bytes(data)
            release=hash_bytes(data)
            if not (vault/release).exists():os.rename(bundle,vault/release)
        archive=vault/release
        data=(archive/'manifest.json').read_bytes()
        check(hash_bytes(data)==release,"归档摘要不一致")
        manifest=json.loads(data)
        verify(archive/'site',manifest)
        live=sites/slug
        # Only exchange a known, reproducible previous release. Never replace an unrelated directory.
        known=False
        if live.exists():
            check(live.is_dir() and not live.is_symlink(),"目标目录不合法")
            for ref in vault.glob('*/manifest.json'):
                if not re.fullmatch('[0-9a-f]{64}',ref.parent.name):continue
                raw=ref.read_bytes()
                if hash_bytes(raw)!=ref.parent.name:continue
                try:
                    verify(live,json.loads(raw));known=True;break
                except ValueError:continue
        check(not live.is_symlink(),"目标不能为链接")
        tmp=root/'live'
        shutil.copytree(archive/'site',tmp)
        verify(tmp,manifest)
        tmp.chmod(0o755)
        for p in tmp.rglob('*'):p.chmod(0o755 if p.is_dir() else 0o644)
        activate(tmp,live,known)
        return dict(release=release,url='https://static.team.example.test/sites/'+slug+'/',spa=manifest['spa'],files=len(manifest['files']))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('slug')
    a=p.add_mutually_exclusive_group(required=True)
    a.add_argument('--source',type=Path)
    a.add_argument('--rollback',metavar="SHA256")
    p.add_argument('--spa',action='store_true')
    p.add_argument('--publish-public',action='store_true',help='确认所有产物均可在互联网公开')
    args=p.parse_args()
    check(VALID.fullmatch(args.slug),"站点名无效")
    if not args.publish_public:
        check(args.source is not None,"回滚会改变公开站点，请显式确认")
        with tempfile.TemporaryDirectory() as temp:
            manifest=stage(args.source,Path(temp)/'site',args.spa)
            result=dict(visible=False,files=len(manifest['files']),release=hash_bytes(serialize(manifest)))
    else:
        check(sys.platform=='linux' and os.geteuid()==0,"请在 ECS 上使用受信任的发布账号")
        os.umask(0o077)
        result=deploy(ROOT,args.slug,args.source,args.spa,args.rollback)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':
    try:main()
    except (ValueError,OSError) as e:raise SystemExit(str(e)) from None
