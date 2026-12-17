"""Conservative admission for a context projection. Pure standard library.

This code never guesses the current model, uploads to an external summarizer,
or runs a shell. The host owns the context meter and native compaction.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import json,os,secrets,tempfile,time
if __package__:
    from . import edone_history as history
else:
    import edone_history as history

GUARD=512
MIN_RESERVE=512
DEFAULT_RESERVE=2048
MAX_WINDOW=128_000_000
MAX_AGE=90
FIELDS={'window_tokens','used_tokens','reserve_tokens'}
class WindowError(ValueError):pass

def require(ok,message):
    if not ok:raise WindowError(message)
def size(text):return len(text.encode('utf-8'))
def encode(data):return json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)

@dataclass(frozen=True)
class Budget:
    window_tokens:int
    used_tokens:int
    reserve_tokens:int=DEFAULT_RESERVE
    def __post_init__(self):
        require(all(type(v) is int for v in vars(self).values()),'请提供宿主实测的窗口和已用 token 整数，不要估算。')
        require(1<=self.window_tokens<=MAX_WINDOW and 0<=self.used_tokens<=self.window_tokens and
                MIN_RESERVE<=self.reserve_tokens<=MAX_WINDOW,'上下文窗口记录无效。请核对窗口容量、已用量和回复预留。')
    @property
    def limit(self):return max(0,self.window_tokens-self.used_tokens-self.reserve_tokens-GUARD)
    @classmethod
    def read(cls,v):
        require(isinstance(v,dict) and {'window_tokens','used_tokens'}<=set(v)<=FIELDS,
                '未获取本轮窗口余量。请由宿主提供 window_tokens 和 used_tokens，或绑定本机窗口文件。')
        return cls(**v)
    def info(self):
        return dict(**vars(self),guard_tokens=GUARD,available_bytes=self.limit,estimate='utf8_byte_bound')

class Host:
    """Pinned private meter. A matching fresh acknowledgement is mandatory in native mode."""
    def __init__(self,target,filename,request=False,timeout=30):
        self.target=target
        self.file=Path(filename).expanduser()
        require(self.file.is_absolute() and not self.file.parent.is_symlink(),'窗口文件应为本机私有目录中的绝对路径。')
        self.request=request;self.timeout=timeout
        self.nonce=None;self.updated=0
    def read(self):
        p=self.file
        try:
            require(p.is_file() and not p.is_symlink() and p.stat().st_size<=4096,'窗口文件无效或过大。')
            if os.name!='nt':
                require(p.stat().st_uid==os.getuid() and not p.stat().st_mode&0o022,'本机窗口文件应由当前用户维护。')
            v=json.loads(p.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError) as ex:
            if isinstance(ex,WindowError):raise
            raise WindowError('无法读取窗口文件，请宿主原子更新本轮记录。') from None
        require(isinstance(v,dict) and v.get('target')==self.target,'窗口记录对应的目标会话有误。')
        stamp=v.get('updated')
        require(type(stamp) in (int,float) and -3<=time.time()-stamp<=MAX_AGE and stamp>=self.updated,
                '当前会话的窗口记录已过期，请由宿主刷新。')
        if self.nonce:require(v.get('request_id')==self.nonce,'宿主尚未确认本次压缩。')
        self.updated=stamp
        return Budget.read({k:v[k] for k in FIELDS if k in v})
    def compact(self,need,prior):
        """Only writes numerical telemetry and an opaque id. Never sends any content."""
        path=self.file.with_name(self.file.name+'.request.json')
        self.nonce=secrets.token_hex(16)
        data=dict(target=self.target,action='compact',request_id=self.nonce,needed_bytes=need,
                  previous_updated=self.updated,updated=time.time(),reserve_tokens=prior.reserve_tokens,guard_tokens=GUARD)
        fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.window-')
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(encode(data))
            # Never overwrite a concurrent, stalled, or unrelated request.
            try:os.link(tmp,path)
            except OSError:raise WindowError('本机压缩请求文件已存在或无法创建。请先核对宿主状态。') from None
            deadline=time.monotonic()+self.timeout
            while time.monotonic()<deadline:
                try:after=self.read()
                except WindowError:
                    time.sleep(.15);continue
                require(self.updated>data['previous_updated'] and prior.window_tokens==after.window_tokens
                        and after.used_tokens<prior.used_tokens and after.reserve_tokens>=prior.reserve_tokens,
                        '宿主未证实本轮已压缩并释放容量，已停止注入。')
                return after
            raise WindowError('等待本机会话压缩超时。请检查宿主适配器并重新同步。')
        finally:
            try:
                if not path.is_symlink() and path.samefile(tmp):path.unlink()
            except OSError:pass
            Path(tmp).unlink(missing_ok=True)

def excerpt(text,n):
    # Cut only optional machine prose. Preserve both the beginning and the outcome.
    if len(text)<=n:return text
    left=(n+1)//2
    return text[:left]+f'\n…〔节选，省略 {len(text)-n} 字〕…\n'+text[-(n-left):]

def project(header,entries,budget,host=None):
    """Fit all sources together. Never truncate a user turn, correction or constraint."""
    def package(lines):return '\n\n'.join(lines)+'\n'
    lines=list(header)
    for labels,item,body in entries:lines.extend([*labels,encode({**item,'body':body})])
    text=package(lines);before=size(text)
    del lines
    native=False
    if host and host.request and before>budget.limit:
        budget=host.compact(before,budget);native=True
    info=dict(bytes_before=before,host_compacted=native)
    if before<=budget.limit:
        return text,dict(**budget.info(),**info,mode='full',bytes_after=before)
    del text
    # Keep source identity, version, digest, detachment notices and trust boundary.
    # Keep event ordering, even for machine-produced events. A digest always refers
    # to the original private file, never to this particular projection.
    chunks=[];longest=64
    for labels,item,body in entries:
        events=history.parse(body) if item.get('src','').startswith('s_') else None
        if events:
            for e in events:
                if e['kind'] not in (*history.KEEP,'constraint'):longest=max(longest,len(e['text']))
        else:longest=max(longest,len(body))
        chunks.append((labels,item,body,events))
    def pack(n):
        out=[*header,'以下是本机压缩的引用。标记为节选的段落并非全文，请按来源版本核对。用户原话、纠偏和明确约束在结构化记录中完整保留。']
        for labels,item,body,events in chunks:
            if events:
                field={'events':[e if e['kind'] in (*history.KEEP,'constraint') else
                                  dict(kind=e['kind'],text=excerpt(e['text'],n)) for e in events]}
            else:field={'body':excerpt(body,n)}
            out.extend([*labels,encode({**item,'local_excerpt':True,**field})])
        return package(out)
    low=64;high=longest
    best=pack(low)
    require(size(best)<=budget.limit,
            '本机压缩后仍无法安全容纳用户原话、纠偏或必要引用。未注入、未回执。请先在宿主压缩当前会话、换用更大窗口或减少关联来源。')
    while low<high:
        mid=(low+high+1)//2
        trial=pack(mid)
        if size(trial)<=budget.limit:low=mid;best=trial
        else:high=mid-1
    return best,dict(**budget.info(),**info,mode='local_excerpt',bytes_after=size(best))
