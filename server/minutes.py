"""One deliberate publication creates a team session and a knowledge entry."""
from __future__ import annotations
from datetime import date
from urllib.parse import urlsplit
from .core import *
from . import handoffs as h

DING=re.compile(r"(?:https://shanji\.dingtalk\.com/app/transcribes/)?([a-zA-Z0-9_-]{6,240})/?")
PREFIX="https://shanji.dingtalk.com/app/transcribes/"
LargeOffset=Annotated[int,Field(ge=0,le=5000000)]
Block=Annotated[int,Field(ge=1,le=160000)]
MAX_TRANSCRIPT=1800000
def source_id(value):
    m=DING.fullmatch(value.split('?',1)[0].split('#',1)[0])
    require(m,"请提供钉钉听记 ID 或 shanji.dingtalk.com 的听记链接",422)
    return m[1]
def record_path(id,version):
    return STATE/"minutes"/id/f"v{version}.json"
def load_minutes(row):
    p=record_path(row['id'],row['version'])
    require(p.is_file(),"听记文件暂不可读",503)
    return json.loads(p.read_text(encoding='utf8'))
def visible(c,id):
    return found(one(c.db,"""SELECT m.*,u.name author FROM minutes m JOIN users u ON u.id=m.owner AND u.active=1
     JOIN sessions s ON s.id=m.id AND s.published=m.version WHERE m.id=? AND m.active=1""",(id,)))
def summary(row,c):
    return dict(id=row['id'],name=row['title'],author=row['author'],mine=row['owner']==c.uid,occurred=row['occurred'],
                updated=row['updated']*1000,source=row['source_url'],category='听记',version=row['version'],
                summary_size=row['summary_size'],transcript_size=row['transcript_size'],
                format="minutes",teacher=row['author'],quality='主动发布',path="听记 / "+row['author'],
                context_url="https://context.team.example.test/?session="+row["id"],
                kb_url="https://kb.team.example.test/?minute="+row['id'])
def queue(c,sid,v,active):
    c.db.execute("INSERT OR REPLACE INTO index_queue VALUES(?,?,?,?,?)",(sid,v,int(active),now(),0))
    c.db.execute("""INSERT INTO markers(name,val) VALUES('minute-generation','1')
        ON CONFLICT(name) DO UPDATE SET val=CAST(markers.val AS INTEGER)+1""")
def serialize(rec):
    parts=[rec['title'],rec['occurred'],rec['source_url']]
    if rec.get('summary'):parts.extend(['## 纪要',rec['summary']])
    if rec.get('transcript'):parts.extend(['## 转写',rec['transcript']])
    return '\n\n'.join(p for p in parts if p)
def handoff_text(rec):
    # Keep the exact uploaded text available, plus a compact entry point for consumers.
    return serialize(rec)
def receipt(rec,id,v,**extra):
    return dict(id=id,version=v,kb_url="https://kb.team.example.test/?minute="+id,
                context_url="https://context.team.example.test/?session="+id,
                summary_size=len(rec["summary"]),transcript_size=len(rec["transcript"]),
                summary_sha256=digest(rec["summary"]),transcript_sha256=digest(rec["transcript"]),
                handoff_sha256=digest(handoff_text(rec)),**extra)
@tool("minutes.publish","仅在用户确认团队公开后，向知识库听记专区和公共会话看板同时发布钉钉听记。summary / transcript 至少一项。更新须提交当前 version 和完整新内容。MCP 需 agent 和 device。",True,source_schema=True)
def publish(c,source:Annotated[str,Field(max_length=2048)],title:Title,confirm_team:bool,
            summary:Annotated[RawText,Field(max_length=250000)]="",transcript:Annotated[RawText,Field(max_length=MAX_TRANSCRIPT)]="",
            occurred:Annotated[str,Field(max_length=10)]="",version:Revision|None=None,
            agent:h.Framework="钉钉 AI 听记",device:h.Device="Web"):
    h.submission(c,"minutes",agent,device,None,None)
    require(confirm_team,"用户尚未确认将听记发布给团队",422)
    require(summary.strip() or transcript.strip(),"请选择纪要、转写或两者",422)
    sid=source_id(source);url=PREFIX+sid
    if occurred:
        try:require(date.fromisoformat(occurred).isoformat()==occurred,"请使用 YYYY-MM-DD",422)
        except ValueError:raise Problem(422,"日期无效") from None
    prev=one(c.db,"SELECT * FROM minutes WHERE source_key=?",(digest(sid),))
    rec=dict(title=title,source_url=url,occurred=occurred,summary=summary,transcript=transcript)
    h.confidential(serialize(rec))
    if prev:
        require(prev['owner']==c.uid,"本条听记已由他人提交，请联系原发布者",409)
        id=prev['id'];v=prev['version']+1
        if prev["active"] and load_minutes(prev)==rec:
            return receipt(rec,id,prev["version"],unchanged=True)
        require(prev["version"]==version,f"该听记已有第 {prev['version']} 版，请先复核后再更新。",409)
        update(c.db,'sessions',id,dict(withdrawn=0))
        if not prev['active']:h.reserve_position(c,id)
    else:
        require(version is None,"找不到此版本，请检查来源",409)
        id=h.create_session(c,title,"钉钉 AI 听记","DingTalk",digest(sid)[:22],"minutes")
        v=1
    atomic(record_path(id,v),dump(rec).encode())
    h.save_version(c,id,v,title,handoff_text(rec),summary or transcript)
    h.remember(c,id,v,agent,device,None,'handoff')
    revoked=h.set_visible(c,h.session(c,id,True),v)
    fields=dict(occurred=occurred,title=title,version=v,summary_size=len(summary),
                transcript_size=len(transcript),active=1,updated=now())
    if prev:update(c.db,"minutes",id,fields)
    else:insert(c.db,'minutes',dict(id=id,source_key=digest(sid),source_url=url,owner=c.uid,created=now(),**fields))
    queue(c,id,v,True)
    return receipt(rec,id,v,revoked=revoked,index_state="queued")
@tool("minutes.withdraw","根据发布版本同时撤回听记和公共会话，撤销所有引用并通知目标。保留本人审计历史。",True)
def withdraw(c,id:Identifier,version:Revision):
    m=visible(c,id)
    require(m["owner"]==c.uid or c.admin)
    require(version==m['version'],"听记已有更新",409)
    count=h.revoke_shared(c,id,"听记已被撤回",True)
    update(c.db,"minutes",id,dict(active=0,updated=now()))
    update(c.db,"sessions",id,dict(withdrawn=1,published=None,updated=now()))
    c.db.execute("DELETE FROM cards WHERE session=?",(id,))
    queue(c,id,version,False)
    return dict(id=id,withdrawn=True,revoked=count)
@tool("minutes.list","浏览团队公开听记。mine=true 可核对本人已撤回版本，便于再次发布。")
def list_minutes(c,q:Query="",mine:bool=False,limit:Limit=40,offset:Offset=0):
    where=""" FROM minutes m JOIN users u ON u.id=m.owner AND u.active=1
        WHERE ((?=1 AND m.owner=?) OR (?=0 AND m.active=1)) AND instr(lower(m.title||u.name),lower(?))>0"""
    args=(int(mine),c.uid,int(mine),q)
    out=rows(c.db,"SELECT m.*,u.name author"+where+' ORDER BY m.updated DESC,m.id LIMIT ? OFFSET ?',(*args,limit,offset))
    return dict(items=[dict(summary(r,c),active=bool(r['active'])) for r in out],total=scalar(c.db,"SELECT count(*)"+where,args))
@tool("minutes.read","读取已公开听记的纪要或转写，长文根据 next 翻页。")
def get(c,id:Identifier,part:Literal["all","summary","transcript"]="all",offset:LargeOffset=0,limit:Block=48000):
    m=visible(c,id);r=load_minutes(m)
    require(h.revision(c,id,m['version'])['sha']==digest(handoff_text(r)),'听记版本校验未通过',503)
    text=serialize(r) if part=="all" else r[part]
    src=one(c.db,"SELECT agent,device,channel FROM session_sources WHERE session=? AND version=?",(id,m['version']))
    return dict(summary(m,c),origin=src,part=part,body=text[offset:offset+limit],length=len(text),sha256=digest(text),
                next=offset+limit if offset+limit<len(text) else None)

def refresh_index(db):
    """Feed the local SAG index. DB visibility and vN in each file name prevent stale reads."""
    directory=KNOWLEDGE/"index"/"听记"
    directory.mkdir(parents=True,exist_ok=True)
    changed=0
    for task in rows(db,"SELECT * FROM index_queue ORDER BY updated LIMIT 80"):
        id=task['id']
        if not re.fullmatch('m_[0-9a-f]{20}',id):continue
        with transaction(db):
            current=one(db,"SELECT * FROM minutes WHERE id=?",(id,))
            if not current or current['version']!=task['version'] or current['active']!=task['active']:continue
            new=directory/f"{id}-v{current['version']}.md"
            if current['active']:atomic(new,('# '+serialize(load_minutes(current))).encode())
            for old in directory.glob(id+'-v*.md'):
                if old!=new or not current['active']:old.unlink()
            db.execute("DELETE FROM index_queue WHERE id=? AND version=?",(id,current['version']))
            changed+=1
    return changed
