"""Durable removal commands for copies EDone actually delivered.

Callers record a copy under the same database transaction as their final
authorization check. Stop triggers also cover indirect administrative changes.
No directory name, prompt or credential is put into the outbox.
"""
from functools import wraps
from typing import Annotated, Literal

from pydantic import Field

from .core import Identifier, digest, found, insert, key, now, one, parsed, require, rows, tool, transaction

Receiver = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Residual = Literal["none", "external_history", "offline_export", "io_error", "uncontrolled", "in_flight"]
Page = Annotated[int, Field(ge=0)]
Limit = Annotated[int, Field(ge=1, le=100)]
COMMAND = ("立即停止依赖该引用的工作。将原文、衍生摘要、结论、检索记录及受管缓存从工作上下文移除。"
           "禁止再读取、引用或转交。停止相关执行并隔离在途结果。无法确认清理时冻结旧会话并报告。"
           "只用仍获授权的依据重建新会话，忽略旧引用。")


def tracked(handler):
    """Serialize the authorization check and copy registration with revocations."""
    @wraps(handler)
    def read(c, *args, **kwargs):
        with transaction(c.db):
            return handler(c, *args, **kwargs)
    return read


def instruction(ref, version):
    return f"REMOVE_CONTEXT · {ref}@v{version} 已失效。{COMMAND}"


def enabled(c):
    return c.channel in ("mcp","web") and c.can("context.pending") and c.can("context.receipt")


def record(c, receiver, *, owner, kind, ref, version, sources, target="", slot="", device="", expires=None):
    """One copy per recipient, receiver, projection and revision. Regrant creates a new id."""
    assert c.db.in_transaction and sources
    managed = bool(receiver and enabled(c))
    sink = digest(receiver) if managed else digest("external:"+(c.token or c.channel)+":"+device)
    args = (c.uid, sink, kind, ref, version, slot, target, device)
    row = one(c.db, """SELECT id FROM cm_copies WHERE actor=? AND sink=? AND kind=? AND ref=?
                       AND version=? AND slot=? AND target=? AND device=? AND stopped IS NULL""", args)
    cid = row["id"] if row else key("cp_")
    if not row:
        insert(c.db, "cm_copies", dict(id=cid, actor=c.uid, owner=owner, channel=c.channel,
            sink=sink, managed=int(managed), kind=kind, ref=ref, version=version, slot=slot,
            target=target, device=device, created=now(), expires=expires))
    c.db.executemany("INSERT OR IGNORE INTO cm_dependencies(copy,source) VALUES (?,?)",
                     [(cid, dep) for dep in sorted(set(sources))])
    return dict(id=cid, managed=managed)


def edge_copy(c, receiver, edge, owner, dst):
    return record(c, receiver, owner=owner, kind="context", ref=edge["id"], version=edge["version"],
                  sources=["edge:"+edge["id"], "session:"+dst["id"]], target=dst["id"],
                  device=dst["device"])


def task_copy(c, receiver, t, plan, kind, *, slot="", device="", outputs=(), run=None, reference=None):
    tid, v = t["id"], plan["version"]
    scope = f"{tid}:{v}"
    refs = ["task:"+scope, "project:"+t["project"], "visibility:"+plan["source"]]
    sealed = parsed(plan["plan"])
    evidence = sealed["evidence"]
    if "memory" in evidence:
        book = sealed["goal"]["memory"]["id"]
        refs.append("book:"+book)
        origin = one(c.db,"SELECT session FROM fm_follow WHERE book=?",(book,))
        if origin:
            refs.append("visibility:"+origin["session"])
    if evidence["source"]["scope"]=="selected":
        refs.append("latest:"+plan["source"])
    refs.extend("doc:"+doc["id"] for doc in evidence["knowledge"])
    if slot:
        refs.append("slot:"+scope+":"+slot)
    if run is not None:
        # A second view of an already bound attempt is a separate receiver.
        refs.extend(["run:"+run["id"],"latest:"+run["target"],"visibility:"+run["target"]])
    if slot=="demo" and sealed["goal"].get("validate_first") and kind in ("result","download"):
        first=found(one(c.db,"""SELECT o.id FROM co_slots s JOIN co_runs r
            ON s.task=r.task AND s.version=r.version AND s.slot=r.slot AND s.attempt=r.attempt
            JOIN co_outputs o ON o.run=r.id WHERE s.task=? AND s.version=? AND s.slot='proposal'
            AND s.detached IS NULL AND o.withdrawn IS NULL""",(tid,v)))
        outputs=[*outputs,("proposal",first["id"])]
    for role, oid in outputs:
        refs.extend(["output:"+oid, "slot:"+scope+":"+role])
        data = found(one(c.db,"""SELECT o.run,o.meta,r.target FROM co_outputs o
                     JOIN co_runs r ON o.run=r.id WHERE o.id=?""",(oid,)))
        refs.extend(["run:"+data["run"],"latest:"+data["target"],"visibility:"+data["target"]])
        for f in parsed(data["meta"])["files"]:
            refs.extend(["visibility:"+f["id"],"latest:"+f["id"]])
    return record(c, receiver, owner=t["owner"], kind=kind, ref=reference or tid, version=v,
                  sources=refs, slot=slot, device=device, expires=plan["expires"])


def bind(c, receiver, run, t, p, work, target):
    if receiver is None:
        return
    require(enabled(c),"接收端缺少移除回执权限，请更新授权。")
    require(one(c.db,"""SELECT id FROM cm_copies WHERE actor=? AND sink=? AND managed=1
             AND kind='packet' AND ref=? AND version=? AND slot=? AND device=? AND stopped IS NULL""",
             (c.uid,digest(receiver),t["id"],p["version"],work.slot,work.device)),
            "请先在同一接收端预览获准的交接包。",409)
    record(c,receiver,owner=t["owner"],kind="packet",ref=t["id"],version=p["version"],
           sources=["run:"+run,"latest:"+target,"visibility:"+target,
                    "task:"+t["id"]+":"+str(p["version"])],slot=work.slot,device=work.device,
           expires=p["expires"])


def expire(db):
    stamp = now()
    db.execute("""UPDATE cm_copies SET stopped=?,reason='expired'
                  WHERE expires<=? AND stopped IS NULL""", (stamp, stamp))
    db.execute("""UPDATE cm_copies SET stopped=?,reason='lease' WHERE stopped IS NULL AND id IN
      (SELECT d.copy FROM co_runs r JOIN cm_dependencies d ON d.source='run:'||r.id
       WHERE r.lease<=? AND r.status IN ('running','waiting_input','uncertain'))""", (stamp,stamp))


def command(r):
    ref = r["ref"]+("/"+r["slot"] if r["slot"] else "")
    return {**r, "op":"REMOVE_CONTEXT", "scope":"all_derived",
            "instruction":instruction(ref, r["version"])+f" 接收副本 {r['id']}。"}


FIELDS = """x.id,x.kind,x.ref,x.version,x.slot,x.target,x.device,x.managed,x.stopped,x.reason,
            m.seq,m.status,m.received,m.completed,m.updated,m.cleared,m.residual"""


@tool("context.pending", "受管接收端按本机随机编号获取未完成的 REMOVE_CONTEXT。重连和每次使用资料前先处理，指令不含原文。")
def pending(c, receiver:Receiver, after:Page=0, limit:Limit=50):
    with transaction(c.db):
        expire(c.db)
        result = rows(c.db, f"""SELECT {FIELDS} FROM cm_copies x JOIN cm_removals m ON x.id=m.copy
              WHERE x.actor=? AND x.sink=? AND x.managed=1 AND m.seq>? AND m.status!='removed'
              ORDER BY m.seq LIMIT ?""", (c.uid, digest(receiver), after, limit+1))
    return dict(items=[command(row) for row in result[:limit]],
                next=result[limit-1]["seq"] if len(result)>limit else None)


@tool("context.receipt", "接收端报告已收到、清理受阻或已从受管工作上下文移除。仅本机可确认，不证明模型历史或导出文件已删除。", True)
def receipt(c, id:Identifier, receiver:Receiver, seq:Annotated[int,Field(gt=0)],
            status:Literal["received","blocked","removed"], generation:Identifier,
            residual:Residual="none", cleared:Annotated[int,Field(ge=0,le=100000)]=0):
    row = found(one(c.db, """SELECT m.* FROM cm_removals m JOIN cm_copies x ON x.id=m.copy
         WHERE m.copy=? AND m.seq=? AND x.actor=? AND x.sink=? AND x.managed=1""",
         (id, seq, c.uid, digest(receiver))))
    if row["status"]=="removed":
        return dict(id=id, seq=seq, status="removed")
    if row["received"]:
        require(row["generation"]==generation,"接收工作区已经改变，请核实原设备。",409)
        if status=="received":
            return dict(id=id,seq=seq,status=row["status"])
    fields = dict(status=status, updated=now(), generation=generation, residual=residual, cleared=cleared)
    if status=="received":
        fields["received"] = row["received"] or now()
    else:
        require(row["received"] and row["status"] in ("received","blocked") and
                generation==row["generation"], "请由接收指令的同一工作区核对并回报", 409)
        if status=="removed":
            require(residual in ("none","external_history","offline_export"),
                    "受管范围仍有未处理的副本或执行", 409)
            fields["completed"] = now()
    c.db.execute("UPDATE cm_removals SET "+",".join(k+"=?" for k in fields)+" WHERE copy=?",
                 (*fields.values(),id))
    return dict(id=id, seq=seq, status=status)


@tool("context.removals", "查看我发出或收到的移除指令。分别展示待送达、已收到、清理受阻、已移除和不可核实的副本。", web_only=True)
def removals(c, direction:Literal["sent","received"]="sent", ref:Identifier|None=None,
             offset:Page=0, limit:Limit=30):
    args = [c.uid]
    cond = "x.actor=?"
    if direction=="sent":
        cond = """(x.owner=? OR (x.kind='journal' AND EXISTS (
          SELECT 1 FROM fm_grants g WHERE g.id=x.ref AND g.issuer=?))
          OR (x.reason='output' AND EXISTS (
          SELECT 1 FROM cm_dependencies d JOIN co_outputs o ON d.source='output:'||o.id
          JOIN co_runs r ON o.run=r.id WHERE d.copy=x.id AND r.actor=? AND o.withdrawn IS NOT NULL)))"""
        args.extend([c.uid,c.uid])
    if ref:
        if direction=="sent" and ref.startswith("mg_"):
            # Only the source owner can follow the one permitted forwarding hop.
            # Holding a child grant must not reveal its siblings or its parent.
            cond += """ AND (x.ref=? OR (x.owner=? AND x.kind='journal' AND
                        x.ref IN (SELECT id FROM fm_grants WHERE parent=?)))"""
            args.extend([ref,c.uid,ref])
        elif ref.startswith("co_"):
            cond += """ AND (x.ref=? OR (x.kind='task_memory' AND EXISTS
                       (SELECT 1 FROM cm_dependencies d WHERE d.copy=x.id
                         AND d.source='task:'||?||':'||x.version)))"""
            args.extend([ref,ref])
        else:
            cond += " AND x.ref=?"
            args.append(ref)
    query = " FROM cm_copies x JOIN cm_removals m ON m.copy=x.id JOIN users u ON u.id=x.actor WHERE "+cond
    with transaction(c.db):
        expire(c.db)
        stats = rows(c.db, "SELECT m.status,count(*) n"+query+" GROUP BY m.status", args)
        result = rows(c.db, f"SELECT {FIELDS},u.name recipient,x.channel"+query+
                      " ORDER BY m.seq DESC LIMIT ? OFFSET ?", (*args,limit+1,offset))
    return dict(items=[command(row) for row in result[:limit]], counts={i["status"]:i["n"] for i in stats},
                next=offset+limit if len(result)>limit else None)
