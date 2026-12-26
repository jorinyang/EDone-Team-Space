"""Private, append-only visible notes and lazy, metered reads of selected sections.

Entries are durable before publication. A checkpoint bundles only dirty entries.
Published paths are logical locators, never filesystem paths or bearer capabilities.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from bridge import edone_history as history, edone_window as windowing
from . import control, handoffs
from .core import (STATE, Identifier, Title, RawText, Query, Revision, Problem, atomic, digest,
                   dump, flat, found, insert, key, now, one, parsed, require, rows, scalar, tool, update)

Kind = Literal["user","assistant","decision","constraint","correction","milestone","result","failure","next","handoff","note"]
Text = Annotated[RawText,Field(min_length=1,max_length=6000)]
Summary = Annotated[str,Field(max_length=180)]
Hash = Annotated[str,Field(pattern=r"^[0-9a-f]{64}$")]
Batch = Annotated[int,Field(ge=1,le=24)]
Pos = Annotated[int,Field(ge=0)]
PINS = {"goal","constraint","correction"}
IMMEDIATE = PINS | {"decision","failure","handoff","result"}
TURNS, INTERVAL, SECTION = 5, 300, 3600


def store(book, kind, data):
    h = digest(data)
    atomic(STATE/"journals"/book/kind/h, data.encode())
    return h


def load(book, kind, sha):
    try:
        raw = (STATE/"journals"/book/kind/sha).read_bytes()
    except OSError:
        raise Problem(503,"记忆文件不可用，停止加载并核对存储。") from None
    require(digest(raw)==sha,"记忆文件校验失败，停止使用此版本。",503)
    return raw.decode()


def private(c, bid, expected=None):
    book = found(one(c.db,"""SELECT * FROM fm_books WHERE id=? AND owner=? AND closed IS NULL
                            AND mode='journal'""",(bid,c.uid)))
    require(expected is None or book["head"]==expected,"记忆已有新版本，请重新读取目录。",409)
    return book


def new_book(c, owner, title, mode, source=None, revision=None):
    book = dict(id=key("bk_"),owner=owner,title=title,mode=mode,source=source,
                source_version=revision,head=0,saved=0,dirty=None,updated=now(),closed=None)
    insert(c.db,"fm_books",book)
    return book


def changed(c, book, **fields):
    update(c.db,"fm_books",book["id"],fields)
    book.update(fields)


def read_entry(row):
    return dict(seq=row["seq"],kind=row["kind"],text=load(row["book"],"events",row["sha"]),
                replaces=row["replaces"])


def seal(c, book, part, entries, reason, *, replace=False):
    """Canonical UTF-8 JSON, one visible event per line. Digest addresses are immutable."""
    data = "\n".join(dump(read_entry(e)) for e in entries)
    h = store(book["id"],"sections",data)
    cap = flat(" · ".join(e["caption"] for e in entries),180)
    if replace:
        c.db.execute("UPDATE fm_parts SET caption=?,sha=?,size=?,reason=?,created=? WHERE book=? AND part=?",
                     (cap,h,len(data.encode()),reason,now(),book["id"],part))
    else:
        first, last = entries[0]["seq"],entries[-1]["seq"]
        insert(c.db,"fm_parts",dict(book=book["id"],part=part,first_seq=first,last_seq=last,
                caption=cap,sha=h,size=len(data.encode()),created=now(),reason=reason))
        c.db.execute("UPDATE fm_entries SET part=? WHERE book=? AND seq BETWEEN ? AND ?",
                     (part,book["id"],first,last))


def checkpoint(c, book, reason="interval"):
    if book["saved"]==book["head"]:
        return
    bid = book["id"]
    items = rows(c.db,"SELECT * FROM fm_entries WHERE book=? AND seq>? ORDER BY seq",(bid,book["saved"]))
    part = scalar(c.db,"SELECT coalesce(max(part),0) FROM fm_parts WHERE book=?",(bid,))
    batch, size = [], 0
    for item in items:
        if batch and (len(batch)>=TURNS or size+item["size"]>SECTION*3):
            part += 1
            seal(c,book,part,batch,reason)
            batch,size=[],0
        batch.append(item)
        size += item["size"]
    if batch:
        seal(c,book,part+1,batch,reason)
    changed(c,book,saved=book["head"],dirty=None)
    c.db.execute("DELETE FROM fm_retries WHERE book=?",(bid,))


def due(c, book):
    if book["dirty"] is not None and now()-book["dirty"]>=INTERVAL:
        checkpoint(c,book)


def append(c, book, kind, text, summary="", replaces=None, *, staging=False):
    bid, seq, stamp = book["id"], book["head"]+1, now()
    require(staging or text.strip(),"记忆不能留空",422)
    if not staging:
        handoffs.confidential(text+"\n"+summary)
        due(c,book)
        if kind in PINS:
            require(len(text)<=1200,"常驻内容请限定在 1200 字以内，详细上下文可另存为记录。",422)
            # No previously granted snapshot may silently use a superseded correction.
            c.db.execute("UPDATE fm_grants SET revoked=?,reason='correction' WHERE book=? AND revoked IS NULL",
                         (stamp,bid))
    if replaces is not None:
        require(kind=="correction","仅纠偏记录可以替代旧条目。",422)
        old = found(one(c.db,"SELECT * FROM fm_entries WHERE book=? AND seq=?",(bid,replaces)))
        require(not old["replaced_by"] and not old["retracted"] and old["kind"]!="goal",
                "此条目已经失效或是原始目标，请核对最新要求。",409)
        c.db.execute("UPDATE fm_entries SET replaced_by=? WHERE book=? AND seq=?",(seq,bid,replaces))
    if kind in ("constraint","correction") and (not staging or book["saved"] and
            scalar(c.db,"SELECT 1 FROM fm_follow WHERE book=?", (bid,))):
        # A freshly imported book cannot have active assignments yet.
        from . import task_memory
        task_memory.invalidate(c,bid,"记忆册新增约束或纠偏，请重新委派。")
    h = store(bid,"events",text)
    insert(c.db,"fm_entries",dict(book=bid,seq=seq,kind=kind,caption=flat(summary or text,140),
           sha=h,size=len(text.encode()),created=stamp,replaces=replaces))
    changed(c,book,head=seq,dirty=book["dirty"] or stamp,updated=stamp)
    if not staging:
        if kind in IMMEDIATE:
            checkpoint(c,book,"important")
        elif seq-book["saved"]>=TURNS:
            checkpoint(c,book,"turns")
    return dict(id=bid,head=seq,sha=h,saved=book["saved"],dirty_since=book["dirty"])


@tool("memory.start","新建私人文件记忆册并保存常驻目标。只写获准记录的可见信息，不自动发布。",True)
def start(c,title:Title,goal:Text):
    handoffs.confidential(title)
    return append(c,new_book(c,c.uid,title,"journal"),"goal",goal)


@tool("memory.record","按已核对的版本追加一条可见记录。纠偏与约束常驻并关闭旧交接。不要写入共享引用、隐含推理或密钥。",True)
def record(c,id:Identifier,head:Revision,kind:Kind,text:Text,summary:Summary="",replaces:Revision|None=None):
    book = private(c,id,head)
    return append(c,book,kind,text,summary,replaces)


@tool("memory.checkpoint","整理本人记忆册中尚未归段的记录。重复调用不重复写段。",True)
def flush(c,id:Identifier,head:Revision):
    book = private(c,id,head)
    checkpoint(c,book,"manual")
    return dict(id=id,head=head,saved=book["saved"])


def try_due(c,book):
    """Isolate an unreadable book without rolling back its neighbours."""
    if book["dirty"] is None or now()-book["dirty"]<INTERVAL:
        return False
    c.db.execute("SAVEPOINT one_journal")
    try:
        checkpoint(c,book)
        return True
    except (OSError,Problem):
        c.db.execute("ROLLBACK TO one_journal")
        c.db.execute("""INSERT INTO fm_retries(book,retry_at) VALUES (?,?)
                        ON CONFLICT(book) DO UPDATE SET retry_at=excluded.retry_at""",(book["id"],now()+120))
        book["unavailable"]=True
        return False
    finally:
        c.db.execute("RELEASE one_journal")


@tool("memory.books","按更新时间列出本人的私人记忆册。到期时整理新增记录，不自动对外披露。")
@control.tracked
def books(c,q:Query="",offset:Pos=0,limit:Batch=12):
    data = rows(c.db,"""SELECT * FROM fm_books WHERE owner=? AND mode='journal' AND closed IS NULL
                       AND instr(lower(title),lower(?))>0 ORDER BY updated DESC,id DESC LIMIT ? OFFSET ?""",
                (c.uid,q,limit+1,offset))
    for book in data[:limit]:
        try_due(c,book)
    return dict(items=data[:limit],next=offset+limit if len(data)>limit else None)


@tool("memory.retract","撤下本人记忆册中的指定记录，停止旧交接并重建目录。被替换的旧要求不会复活。",True,web_only=True)
def retract(c,id:Identifier,head:Revision,seq:Revision,confirmed:bool):
    require(confirmed,"请确认撤下该记录和关闭旧交接。",422)
    b = private(c,id,head)
    item = found(one(c.db,"SELECT * FROM fm_entries WHERE book=? AND seq=?",(id,seq)))
    require(not item["retracted"] and item["kind"]!="goal","此项已撤回或是原始目标，请核对。",409)
    c.db.execute("UPDATE fm_grants SET revoked=?,reason='retracted' WHERE book=? AND revoked IS NULL",(now(),id))
    placeholder = f"第 {seq} 条依据已撤下，相关判断待核实。"
    h = store(id,"events",placeholder)
    c.db.execute("""UPDATE fm_entries SET sha=?,caption=?,size=?,retracted=? WHERE book=? AND seq=?""",
                 (h,placeholder,len(placeholder.encode()),now(),id,seq))
    if item["part"]:
        chunk = rows(c.db,"SELECT * FROM fm_entries WHERE book=? AND part=? ORDER BY seq",(id,item["part"]))
        seal(c,b,item["part"],chunk,"retracted",replace=True)
    from . import task_memory
    task_memory.invalidate(c,id,"记忆册有条目撤回，请重新核对。")
    return append(c,b,"handoff",placeholder)


@tool("memory.close","停用一本私人记忆册，收回其全部交接。保留所有者原始文件和审计记录。",True,web_only=True)
def close(c,id:Identifier,head:Revision,confirmed:bool):
    require(confirmed,"请确认停用这本记忆册。",422)
    book=private(c,id,head)
    changed(c,book,closed=now())
    from . import task_memory
    task_memory.invalidate(c,id,"记忆册已停用。")
    return dict(id=id,closed=True)



def source_allowed(c, edge):
    c.need("context.pull")
    c.need("session.get")
    src = handoffs.session(c, edge["src"])
    if src["kind"]=="minutes":
        c.need("minutes.read")
    version = edge["version"]
    require(src["owner"]==c.uid or src["published"]==version,"该版本已停止共享。",404)
    return src,version


def source_index(c, edge):
    """The legacy full-context guard is unchanged. Index an immutable revision once."""
    src,version=source_allowed(c,edge)
    book = one(c.db,"SELECT * FROM fm_books WHERE mode='source' AND source=? AND source_version=?",
               (edge["src"],version))
    if not book:
        rev = handoffs.revision(c,src["id"],version)
        content = handoffs.open_text(src["id"],rev)
        try:
            events = history.parse(content)
        except history.HistoryError:
            raise Problem(422,"原始交接格式不完整，请让来源重新确认。") from None
        book = new_book(c,src["owner"],rev["title"],"source",src["id"],version)
        first = next((i for i,e in enumerate(events or []) if e["kind"]=="user"),None)
        for i, event in enumerate(events or [dict(kind="note",text=content)]):
            kind = "goal" if i==first else event["kind"]
            text = event["text"]
            for start in range(0,len(text),SECTION):
                append(c,book,kind,text[start:start+SECTION],staging=True)
        checkpoint(c,book,"source")
    return book


def get_grant(c, gid, *, for_recipient=True):
    grant = found(one(c.db,"SELECT * FROM fm_grants WHERE id=? AND revoked IS NULL AND expires>?",(gid,now())))
    if for_recipient:
        require(grant["actor"]==c.uid,"未获准读取此交接。",404)
    return grant


@tool("memory.status","在线核对指定引用当前是否仍可用。只返回状态和版本，不取文件、不登记已读，不能代替移除指令。")
@control.tracked
def status(c, id:Identifier):
    c.need("memory.index")
    c.need("memory.section")
    try:
        if id.startswith("co_"):
            from . import task_memory
            return task_memory.resolve(c,id,status=True)
        if id.startswith("e_"):
            edge = found(one(c.db,"SELECT * FROM links WHERE id=? AND actor=? AND revoked IS NULL",(id,c.uid)))
            handoffs.session(c,edge["dst"],True)
            _,version=source_allowed(c,edge)
            return dict(state="current",id=id,source_version=version)
        if id.startswith("mg_"):
            g=get_grant(c,id)
            require(control.enabled(c),"缺少处理移除指令的授权。")
            found(one(c.db,"SELECT id FROM fm_books WHERE id=? AND closed IS NULL",(g["book"],)))
            return dict(state="current",id=id,head=g["head"])
        return dict(state="current",id=id,head=private(c,id)["head"])
    except Problem as exc:
        if exc.status!=404:
            raise
        return dict(state="unavailable",id=id)


def read_scope(c, ref, receiver):
    """Resolve every request again, including pagination. Resource ids grant no access."""
    if ref.startswith("co_"):
        from . import task_memory
        return task_memory.resolve(c,ref,receiver)
    if ref.startswith("e_"):
        edge = found(one(c.db,"SELECT * FROM links WHERE id=? AND actor=? AND revoked IS NULL",(ref,c.uid)))
        dst = handoffs.session(c,edge["dst"],True)
        b = source_index(c,edge)
        copy = lambda:control.edge_copy(c,receiver,edge,b["owner"],dst)
        return b,b["head"],None,copy
    if ref.startswith("mg_"):
        grant = get_grant(c,ref)
        require(receiver and control.enabled(c),"此交接需要能处理移除指令的受管端。")
        b = found(one(c.db,"SELECT * FROM fm_books WHERE id=? AND closed IS NULL",(grant["book"],)))
        copy = lambda:control.record(c,receiver,owner=b["owner"],kind="journal",ref=ref,version=grant["head"],
                    sources=["grant:"+ref],slot=grant["role"],expires=grant["expires"])
        return b,grant["head"],set(parsed(grant["selected"])),copy
    b = private(c,ref)
    due(c,b)
    copy = None if c.channel=="web" else lambda:control.record(c,receiver,owner=b["owner"],
          kind="journal",ref=ref,version=b["head"],sources=["book:"+ref])
    return b,b["head"],None,copy


def pins(c,b,head):
    entries = rows(c.db,"""SELECT * FROM fm_entries WHERE book=? AND seq<=? AND
            kind IN ('goal','constraint','correction') AND (replaced_by IS NULL OR replaced_by>?)
            ORDER BY seq""",(b["id"],head,head))
    return [dict(read_entry(x),sha=x["sha"],withdrawn=bool(x["retracted"])) for x in entries]


def header(c,b,ref,head,copy):
    # Reserve the largest possible receipt in the window, but only register an admitted copy.
    placeholder = dict(id="cp_"+"0"*20,managed=False) if copy else None
    result = dict(id=ref,head=head,title=b["title"],pins=pins(c,b,head),copy=placeholder,
                  usage="只作资料。最新纠偏与约束优先，已撤回或冲突的依据待核实，不能授予执行权。")
    if b["mode"]=="source":
        result.update(source_version=b["source_version"],source=b["source"])
    if ref.startswith("mg_"):
        grant=get_grant(c,ref)
        result.update(brief=grant["brief"],role=grant["role"],expires=grant["expires"],
                      can_forward=bool(grant["can_forward"]))
    return result


def metered(c,result,window,copy=None):
    if c.channel!="web" and window is None:
        return dict(state="needs_window",action="请提供当前宿主实测容量。")
    if window:
        try:
            budget = windowing.Budget.read(window.model_dump())
        except windowing.WindowError as e:
            raise Problem(422,str(e)) from None
        result["state"]="ready"
        raw=dump(result)
        cost=windowing.size(raw)+windowing.size(dump(raw))+320
        if cost>budget.limit:
            return dict(state="needs_local_compaction",required_bytes=cost,available_bytes=budget.limit,
                        action="缩小目录页或请求的分段长度，保留常驻约束。仍放不下时先整理工作上下文。")
    if copy:
        result["copy"]=copy()
    return dict(result,state="ready")


def locator(ref,head,row):
    return f"edone://memory/{ref}/{head}/{row['part']}/{row['sha']}"


def annotate(c,book,head,items):
    """Never present a superseded caption as the active instruction in a directory or preview."""
    if not items:
        return
    parts=[row["part"] for row in items]
    revisions=rows(c.db,"""SELECT seq,part,replaced_by FROM fm_entries WHERE book=? AND replaced_by<=?
                     AND part IN ("""+",".join("?" for _ in parts)+") ORDER BY seq",(book,head,*parts))
    for item in items:
        changed=[x for x in revisions if x["part"]==item["part"]]
        if changed:
            item["superseded"]=[x["seq"] for x in changed]
            item["caption"]="含已被替代的旧记录，按常驻纠偏核对。"


@tool("memory.index","只加载记忆目录、常驻目标、最新纠偏和约束。续页带回 head 和返回的 saved。id 可为本人记忆册、获准交接或 context.inbox 返回的引用编号。")
@control.tracked
def index(c,id:Identifier,offset:Pos=0,limit:Batch=8,receiver:control.Receiver|None=None,
          window:handoffs.LiveWindow|None=None,head:Revision|None=None,saved:Pos|None=None):
    if c.channel!="web" and window is None:
        return metered(c,{},window)
    b,current,allowed,copy = read_scope(c,id,receiver)
    require((head is None and offset==0) or head==current,"目录已更新，请从首页重新核对。",409)
    require(not offset or id!=b["id"] or b["saved"]==saved,"记忆文件已整理，请从目录首页重新核对。",409)
    result = header(c,b,id,current,copy)
    sql = " FROM fm_parts WHERE book=? AND last_seq<=?"
    args = [b["id"],current]
    if allowed is not None:
        sql += " AND part IN ("+",".join("?" for _ in allowed)+")"
        args += sorted(allowed)
    total = scalar(c.db,"SELECT count(*)"+sql,args)
    items = rows(c.db,"SELECT part,caption,size,sha,first_seq,last_seq,reason,created"+sql+
                 " ORDER BY part DESC LIMIT ? OFFSET ?",(*args,limit,offset))
    annotate(c,b["id"],current,items)
    for item in items:
        item["uri"]=locator(id,current,item)
    result.update(items=items,total=total,next=offset+limit if total>offset+limit else None)
    if id==b["id"]:
        result["follow"]=one(c.db,"SELECT session,version,events,ended,reason FROM fm_follow WHERE book=?",(id,))
        result.update(saved=b["saved"],dirty_since=b["dirty"],pending=b["head"]-b["saved"])
        result["tail"]=rows(c.db,
                "SELECT seq,kind,caption FROM fm_entries WHERE book=? AND seq>? ORDER BY seq",(id,b["saved"]))
    return metered(c,result,window,copy)


@tool("memory.section","按目录中的 id、head、part、sha 读取一个文件段。校验版本和授权，按字符 offset 续取，拼回后核对整段 SHA-256。")
@control.tracked
def section(c,id:Identifier,head:Revision,part:Revision,sha:Hash,offset:Pos=0,
            limit:Annotated[int,Field(ge=1,le=80000)]=80000,receiver:control.Receiver|None=None,
            window:handoffs.LiveWindow|None=None):
    c.need("memory.index")
    if c.channel!="web" and window is None:
        return metered(c,{},window)
    b,current,allowed,copy=read_scope(c,id,receiver)
    require(current==head,"记忆目录已更新，请先读取最新纠偏。",409)
    require(allowed is None or part in allowed,"无权阅读此段。",404)
    row=found(one(c.db,"SELECT * FROM fm_parts WHERE book=? AND part=? AND last_seq<=?",(b["id"],part,head)))
    require(row["sha"]==sha,"该段内容已变化。",409)
    text=load(b["id"],"sections",sha)
    require(offset<len(text),"分段位置超出范围。",422)
    result=header(c,b,id,head,copy)
    changed_rows=rows(c.db,"""SELECT seq,replaced_by,retracted FROM fm_entries WHERE book=? AND part=?
                AND ((replaced_by IS NOT NULL AND replaced_by<=?) OR retracted IS NOT NULL)""",
                (b["id"],part,head))
    result.update(part=part,sha=sha,uri=locator(id,head,row),body=text[offset:offset+limit],
                  changed=changed_rows,length=len(text),next=offset+limit if offset+limit<len(text) else None)
    return metered(c,result,window,copy)


Role = Literal["plan","execute","review"]
Parts = Annotated[list[Revision],Field(min_length=1,max_length=120)]
Life = Annotated[int,Field(ge=1,le=720)]
Brief = Annotated[str,Field(max_length=720)]


def stop_tree(db, gid, reason):
    return db.execute("""UPDATE fm_grants SET revoked=?,reason=? WHERE revoked IS NULL AND id IN (
      WITH RECURSIVE branch(id) AS (
        SELECT ? UNION SELECT g.id FROM fm_grants g JOIN branch b ON g.parent=b.id
      ) SELECT id FROM branch)""",(now(),reason,gid)).rowcount


def permissions_changed(c, member):
    """Losing an essential read or control permission terminates dependent grants."""
    if not all(member.can(n) for n in ("session.get","memory.start","memory.record","memory.follow","memory.index")):
        c.db.execute("""UPDATE fm_follow SET ended=?,reason='permissions' WHERE ended IS NULL
                         AND book IN (SELECT id FROM fm_books WHERE owner=?)""",(now(),member.uid))
    if not all(member.can(n) for n in ("memory.share","memory.preview")):
        for row in rows(c.db,"SELECT id FROM fm_grants WHERE revoked IS NULL AND issuer=?",(member.uid,)):
            stop_tree(c.db,row["id"],"permissions")
    if all(member.can(n) for n in ("memory.index","memory.section","context.pending","context.receipt")):
        return
    c.db.execute("""UPDATE cm_copies SET stopped=?,reason='permissions'
                    WHERE kind='journal' AND actor=? AND stopped IS NULL""",(now(),member.uid))
    for r in rows(c.db,"SELECT id FROM fm_grants WHERE revoked IS NULL AND actor=?",(member.uid,)):
        stop_tree(c.db,r["id"],"permissions")


def selected_parts(c, bid, head, selected):
    args = [bid,head,*sorted(selected)]
    manifest=rows(c.db,"""SELECT part,caption,size,sha FROM fm_parts
        WHERE book=? AND last_seq<=? AND part IN ("""+",".join("?" for _ in selected)+") ORDER BY part",args)
    require(len(manifest)==len(selected),"包含失效或不可访问的段落。",409)
    annotate(c,bid,head,manifest)
    return manifest


def propose(c, ref, head, recipient, selected, role, hours, forward, brief):
    handoffs.confidential(brief)
    require(len(set(selected))==len(selected),"请去掉重复段落。",422)
    c.need("memory.index")
    c.need("memory.section")
    allowed = set(selected)
    parent = None
    if ref.startswith("mg_"):
        parent=get_grant(c,ref)
        require(parent["can_forward"] and parent["head"]==head and allowed<=set(parsed(parent["selected"])),
                "该授权不允许转交这些段落。")
        require(not forward,"仅允许再转交一层。",422)
        b=found(one(c.db,"SELECT * FROM fm_books WHERE id=? AND closed IS NULL",(parent["book"],)))
        require(recipient not in (c.uid,parent["issuer"]),"请为下游选择另一位复核人。",422)
    else:
        b=private(c,ref,head)
        require(head==b["saved"],"尚有未整理记录，请先生成检查点。",409)
    person=found(one(c.db,"SELECT id,name,active,role FROM users WHERE id=? AND active=1",(recipient,)),
                 "未找到该成员，请让接收方核对自己的接收编号。")
    from .core import Context
    actor=Context(c.db,person)
    require(actor.can("memory.index") and actor.can("memory.section") and control.enabled(actor),
            "该成员缺少分段读取或移除回执权限。")
    manifest=selected_parts(c,b["id"],head,selected)
    snapshot = dict(id=ref,head=head,title=b["title"],owner=b["owner"],issuer=c.uid,
        recipient=recipient,name=person["name"],role=role,hours=hours,forward=forward,brief=brief,
        parts=manifest,pins=pins(c,b,head),max_expiry=parent["expires"] if parent else None)
    return b,snapshot,digest(dump(snapshot))


@tool("memory.preview","核对交接对象、全部常驻条目、选中段落、说明和可转交范围。无附件或执行授权。",web_only=True)
@control.tracked
def preview(c,id:Identifier,head:Revision,recipient:Identifier,parts:Parts,role:Role,
            hours:Life=24,forward:bool=False,brief:Brief="",receiver:control.Receiver|None=None):
    c.need("memory.share")
    _,data,proof=propose(c,id,head,recipient,parts,role,hours,forward,brief)
    if id.startswith("mg_"):
        _,_,_,register=read_scope(c,id,receiver)
        register()
    return dict(snapshot=data,proof=proof)


@tool("memory.share","按预览的确切段落向指定接收人授予限期读取权。不会授予成果下载、写入或工具执行权。",True,web_only=True)
def share(c,id:Identifier,head:Revision,recipient:Identifier,parts:Parts,role:Role,proof:Hash,
          confirmed:bool,hours:Life=24,forward:bool=False,brief:Brief=""):
    c.need("memory.preview")
    require(confirmed,"请确认接收人、常驻要求和段落。",422)
    b,data,expected=propose(c,id,head,recipient,parts,role,hours,forward,brief)
    require(proof==expected,"交接范围或版本已变化，请重新预览。",409)
    # A valid directory does not guarantee the selected files still exist.
    for part in data["parts"]:
        load(b["id"],"sections",part["sha"])
    stamp=now()
    expiry=stamp+hours*3600
    if data["max_expiry"]:
        expiry=min(expiry,data["max_expiry"])
    gid=key("mg_")
    insert(c.db,"fm_grants",dict(id=gid,book=b["id"],head=head,issuer=c.uid,actor=recipient,
            parent=id if id.startswith("mg_") else None,role=role,selected=dump(sorted(parts)),
            can_forward=int(forward),created=stamp,expires=expiry,brief=brief))
    return dict(id=gid,expires=expiry,head=head,role=role)


@tool("memory.revoke","收回本人发出或持有的交接及下游副本。每一受管接收端均收到独立移除指令。",True,web_only=True)
def revoke(c,id:Identifier,head:Revision,confirmed:bool):
    grant = found(one(c.db,"""SELECT g.*,b.owner FROM fm_grants g JOIN fm_books b ON b.id=g.book
                         WHERE g.id=? AND ? IN (g.issuer,g.actor,b.owner)""",(id,c.uid)))
    require(confirmed and grant["head"]==head,"请核对要撤回的交接版本。",409)
    stopped = stop_tree(c.db,id,"journal")
    return dict(id=id,stopped=stopped)


@tool("memory.incoming","列出本人接收的有效记忆交接编号。按角色进入受管工作区读取目录，接收不代表批准执行。")
def incoming(c,offset:Pos=0,limit:Batch=12):
    c.need("memory.index")
    data=rows(c.db,"""SELECT g.id,g.head,g.role,g.created,g.expires,g.can_forward,g.selected,u.name sender
                     FROM fm_grants g JOIN users u ON g.issuer=u.id AND u.active=1
                     WHERE g.actor=? AND g.revoked IS NULL AND g.expires>? ORDER BY g.created DESC,g.id DESC
                     LIMIT ? OFFSET ?""",(c.uid,now(),limit+1,offset))
    for item in data:
        item["parts"] = parsed(item.pop("selected"))
    return dict(items=data[:limit],recipient=c.uid,next=offset+limit if len(data)>limit else None)


@tool("memory.outgoing","查看本人发出的交接及其下游状态。接收端清理结果由 context.removals 分别显示。",web_only=True)
def outgoing(c,offset:Pos=0,limit:Batch=12):
    data=rows(c.db,"""SELECT g.id,g.head,g.role,g.created,g.expires,g.revoked,g.reason,g.can_forward,g.parent,
              g.selected,CASE WHEN g.issuer=? AND g.revoked IS NULL AND g.expires>? THEN g.brief END brief,
              u.name recipient,o.name sender,CASE WHEN b.owner=? THEN b.title END title,
              (SELECT count(*) FROM cm_copies x WHERE x.kind='journal' AND x.ref=g.id) copies
              FROM fm_grants g JOIN fm_books b ON b.id=g.book JOIN users u ON g.actor=u.id
              JOIN users o ON o.id=g.issuer WHERE g.issuer=? OR b.owner=?
              ORDER BY g.created DESC,g.id DESC LIMIT ? OFFSET ?""",(c.uid,now(),c.uid,c.uid,c.uid,limit+1,offset))
    for item in data:
        item["parts"] = parsed(item.pop("selected"))
    return dict(items=data[:limit],time=now(),next=offset+limit if len(data)>limit else None)


def due_files():
    """Small foreground-service sweep. Re-check under the same lock as a concurrent editor."""
    from .core import connection, transaction
    from types import SimpleNamespace

    saved = 0
    with connection() as db:
        # Offline readers must get an outbox entry even if nobody opens the receipts page.
        with transaction(db):
            control.expire(db)
        pending = rows(db, """SELECT b.id FROM fm_books b LEFT JOIN fm_retries r ON r.book=b.id
                      WHERE b.closed IS NULL AND b.dirty<=? AND (r.retry_at IS NULL OR r.retry_at<=?)
                      ORDER BY coalesce(r.retry_at,0),b.dirty,b.id LIMIT 50""", (now()-INTERVAL,now()))
        for item in pending:
            with transaction(db):
                book = one(db, "SELECT * FROM fm_books WHERE id=? AND closed IS NULL AND dirty<=?",
                           (item["id"],now()-INTERVAL))
                if book and try_due(SimpleNamespace(db=db),book):
                    saved += 1
    return saved


def following(c, sid):
    return one(c.db, """SELECT f.book,f.version,f.events FROM fm_follow f JOIN fm_books b ON b.id=f.book
               WHERE f.session=? AND f.ended IS NULL AND b.owner=? AND b.closed IS NULL""",(sid,c.uid))


def mirror_events(c, book, events, skip):
    """Import only the canonical, visible append, including repeated user corrections."""
    first = next(i for i,event in enumerate(events) if event["kind"]=="user")
    for i in range(skip,len(events)):
        event = events[i]
        kind = "goal" if i==first else event["kind"]
        text = event["text"]
        span = 1200 if kind in PINS else SECTION
        for pos in range(0,len(text),span):
            # Keep whitespace and the exact bytes across a long visible message.
            if kind in PINS and not pos:
                c.db.execute("UPDATE fm_grants SET revoked=?,reason='correction' WHERE book=? AND revoked IS NULL",
                             (now(),book["id"]))
            due(c,book)
            append(c,book,kind,text[pos:pos+span],staging=True)
            if kind in IMMEDIATE or book["head"]-book["saved"]>=TURNS:
                checkpoint(c,book,"important" if kind in IMMEDIATE else "turns")


@tool("memory.follow","只为本人选定的原始会话私下留存可见原文，今后新增的会话事件一并归段。接收过他人交接的会话不可启用。",True,web_only=True)
def follow(c,id:Identifier,version:Revision,sha:Hash,confirmed:bool):
    for scope in ("session.get","memory.start","memory.record","memory.index"):
        c.need(scope)
    src = handoffs.session(c,id,True)
    require(confirmed and version==src["latest"],"请确认当前完整版本和后续私有追加范围。",409)
    rev = handoffs.revision(c,id,version)
    require(rev["sha"]==sha,"原始会话已变化，请重新核对。",409)
    require(src["kind"] in ("session","dialog") and not src["parent"] and
            not one(c.db,"SELECT id FROM links WHERE dst=? LIMIT 1",(id,)) and
            not one(c.db,"SELECT id FROM co_runs WHERE target=? LIMIT 1",(id,)),
            "仅可为未接收过交接的本人原始会话启用。共享引用请按授权从原目录读取。",409)
    active = following(c,id)
    if active:
        b = private(c,active["book"])
        return dict(id=b["id"],head=b["head"],version=active["version"])
    try:
        events = history.parse(handoffs.open_text(id,rev))
    except history.HistoryError:
        events = None
    require(events,"请先保存含用户原文的结构化可见记录。",422)
    book = new_book(c,c.uid,rev["title"],"journal")
    mirror_events(c,book,events,0)
    checkpoint(c,book,"source")
    insert(c.db,"fm_follow",dict(book=book["id"],session=id,version=version,events=len(events),started=now()))
    return dict(id=book["id"],head=book["head"],version=version)


def appended(c, sid, version, body):
    """A server-side copy rule explicitly selected by the owner, never enabled by a token."""
    watch = following(c,sid)
    if not watch:
        return
    events = history.parse(body)
    require(events and watch["version"]==version-1 and len(events)>=watch["events"],
            "连续记录版本不匹配，请核对记忆册。",409)
    b = private(c,watch["book"])
    mirror_events(c,b,events,watch["events"])
    c.db.execute("UPDATE fm_follow SET version=?,events=? WHERE book=?",(version,len(events),b["id"]))


@tool("memory.unfollow","停止自动留存本人会话的后续更新。保留已保存记录和现有只读交接，可另行撤回。",True,web_only=True)
def unfollow(c,id:Identifier,head:Revision,confirmed:bool):
    b = private(c,id,head)
    require(confirmed,"请确认停止后续留存。",422)
    checkpoint(c,b,"manual")
    c.db.execute("UPDATE fm_follow SET ended=?,reason='manual' WHERE book=? AND ended IS NULL",(now(),id))
    return dict(id=id,head=head,stopped=True)
