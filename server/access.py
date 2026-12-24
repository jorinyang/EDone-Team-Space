"""User and device permissions. Raw access secrets are returned only at issuance."""
from .core import *
from .auth import ticket,verify_member,ensure_user
from .handoffs import revoke_shared, revoke
from .minutes import queue

class TokenRequest(Model):
    label:Title
    scopes:list[Annotated[str,Field(pattern=r'^[a-zA-Z0-9_.-]{1,100}$')]]|None=None
    days:Annotated[int,Field(ge=1,le=365)]=90

class SetUser(Model):
    role:Literal["member","editor","admin"]
    active:bool
    grants:dict[str,bool]

class Invite(Model):
    ding:Identifier

def tokens(c,uid):
    require(c.channel=="web" and (c.uid==uid or c.admin))
    items=rows(c.db,"""SELECT t.id,t.label,t.prefix,t.scopes,t.created,t.last_used,COALESCE(g.valid_until,t.expires) expires,
        t.revoked,g.client AS oauth_client,g.resource,g.scope AS oauth_scope,t.expires AS access_expires FROM tokens t
        LEFT JOIN oauth_grants g ON t.id=g.id WHERE t.uid=? ORDER BY t.created DESC,t.rowid DESC LIMIT 100""",(uid,))
    for r in items:r['scopes']=parsed(r['scopes'])
    return items
def issue(c,label,scopes,days):
    require(c.channel=="web")
    available=set(Context(c.db,c.user,"mcp").allowed())
    allowed=available if scopes is None else set(scopes)
    require(allowed and allowed<=available,"请选择自己拥有的至少一项权限",422)
    require(scalar(c.db,"SELECT count(*) FROM tokens t LEFT JOIN oauth_grants g ON g.id=t.id WHERE t.uid=? AND COALESCE(g.valid_until,t.expires)>? AND t.revoked IS NULL",(c.uid,now()))<32,"个人有效令牌最多 32 个，请清理旧设备",409)
    secret="ed_"+ticket();mid=key("tk_")
    record=dict(id=mid,uid=c.uid,label=label,digest=digest(secret),prefix=secret[:10],
                scopes=dump(sorted(allowed)),created=now(),expires=now()+days*86400)
    insert(c.db,'tokens',record);audit(c,"token.issue",target=mid)
    return dict(id=mid,token=secret,scopes=sorted(allowed),label=label,expires=record["expires"],
                endpoint="https://mcp.team.example.test/mcp")
def revoke_token(c,mid,rotate=False,days=90):
    with transaction(c.db):
        row=found(one(c.db,"SELECT * FROM tokens WHERE id=? AND revoked IS NULL",(mid,)))
        require(c.channel=="web" and (row['uid']==c.uid or (c.admin and not rotate)))
        require(not (rotate and mid.startswith("oa_")),"OAuth 授权请从客户端重新登录，不能转换为个人令牌",409)
        update(c.db,"tokens",mid,dict(revoked=now()))
        audit(c,"token.rotate" if rotate else "token.revoke",target=mid)
        if rotate:return issue(c,row['label'],sorted(set(parsed(row['scopes']))&set(c.allowed())),days)
        return dict(id=mid,revoked=True)
def members(c):
    c.admin_only()
    people=rows(c.db,"""SELECT u.id,u.name,u.role,u.active,u.created,u.seen, (SELECT count(*) FROM tokens t LEFT JOIN oauth_grants g ON g.id=t.id
        WHERE t.uid=u.id AND t.revoked IS NULL AND COALESCE(g.valid_until,t.expires)>?) credentials FROM users u ORDER BY u.role='admin' DESC,u.seen DESC""",(now(),))
    for person in people:
        person['grants']={r[0]:bool(r[1]) for r in c.db.execute('SELECT tool,allow FROM grants WHERE uid=?',(person["id"],))}
    return people
def add_member(c,data):
    c.admin_only()
    u=ensure_user(c.db,verify_member(data.ding),login=False)
    audit(c,"member.register",target=u['id'])
    return dict(id=u['id'],name=u['name'])
def manage(c,uid,data):
    c.admin_only()
    require(set(data.grants)<=set(TOOLS),'包含未知能力',422)
    require(uid!=c.uid or (data.active and data.role=='admin'),"不能在本次操作中停用自己或移除自己的管理员身份",409)
    with transaction(c.db):
        u=found(one(c.db,'SELECT * FROM users WHERE id=?',(uid,)))
        before={r[0]:bool(r[1]) for r in c.db.execute('SELECT tool,allow FROM grants WHERE uid=?',(uid,))}
        update(c.db,"users",uid,dict(active=int(data.active),role=data.role))
        c.db.execute("DELETE FROM grants WHERE uid=?",(uid,))
        for name,v in data.grants.items():c.db.execute("INSERT INTO grants VALUES(?,?,?)",(uid,name,int(v)))
        # A team session and a knowledge entry can refer to the same minutes.
        # Once a member loses read access, restoring it must not silently
        # reattach a previous meeting to a running agent.
        after=Context(c.db,dict(u,role=data.role,active=int(data.active)))
        from .collab import permissions_changed
        permissions_changed(c,after)
        from . import journal
        journal.permissions_changed(c,after)
        if not after.can("compute.use"):
            c.db.execute("UPDATE compute_keys SET revoked=? WHERE uid=? AND revoked IS NULL",(now(),uid))
        # Removing approval rights closes grants already issued by this member.
        # Restoring the role must never silently reopen guest links.
        if not (after.can("case.exhibit") and after.can("case.read")):
            c.db.execute("UPDATE case_exhibits SET revoked=?,revoked_by=? WHERE publisher=? AND revoked IS NULL",
                         (now(),c.uid,uid))
        for allowed,condition in ((after.can("minutes.read"),"substr(source_id,1,2)='m_'"),
                                  (after.can("kb.read"),"substr(source_id,1,2)<>'m_'")):
            if allowed:continue
            c.db.execute("""UPDATE case_exhibits SET revoked=?,revoked_by=? WHERE publisher=? AND revoked IS NULL
                AND item IN (SELECT id FROM case_files WHERE """+condition+")",(now(),c.uid,uid))
        if not all(after.can(n) for n in ("session.get","context.pull","context.inbox")):
            for edge in rows(c.db,"SELECT id FROM links WHERE actor=? AND revoked IS NULL",(uid,)):
                revoke(c,edge["id"],"会话或上下文读取权限已收回")
        if not after.can("minutes.read"):
            for edge in rows(c.db,"""SELECT e.id FROM links e JOIN sessions s ON s.id=e.src
                 WHERE e.actor=? AND s.kind='minutes' AND e.revoked IS NULL""",(uid,)):
                revoke(c,edge["id"],"听记读取权限已收回")
        if not data.active:
            from .contributions import revoke_source_exhibits
            revoke_source_exhibits(c,uid)
            c.db.execute("""UPDATE case_exhibits SET revoked=?,revoked_by=? WHERE revoked IS NULL
                          AND item IN (SELECT id FROM case_files WHERE owner=?)""",(now(),c.uid,uid))
            c.db.execute("UPDATE case_files SET team=NULL WHERE owner=?",(uid,))
            c.db.execute("UPDATE tokens SET revoked=? WHERE uid=? AND revoked IS NULL",(now(),uid))
            c.db.execute("DELETE FROM logins WHERE uid=?",(uid,))
            c.db.execute("UPDATE workflows SET enabled=0 WHERE owner=?",(uid,))
            for sess in rows(c.db,"SELECT id,kind,latest FROM sessions WHERE owner=? AND published IS NOT NULL",(uid,)):
                sid=sess["id"];revoke_shared(c,sid,"发布账号已停用",True)
                update(c.db,"sessions",sid,dict(published=None))
                if sess['kind']=='minutes':
                    update(c.db,"sessions",sid,dict(withdrawn=1))
                    update(c.db,'minutes',sid,dict(active=0))
                    queue(c,sid,sess['latest'],False)
        for name in set(before)|set(data.grants):
            if before.get(name)!=data.grants.get(name):
                audit(c,"access."+name,str(data.grants.get(name,'inherit')),uid)
        audit(c,'member.update',data.role if data.active else "disabled",uid)
    return dict(id=uid,saved=True)

def history(c,uid=None,limit=60,before=None,action=""):
    if not c.admin:uid=c.uid
    return rows(c.db,"""SELECT * FROM audit WHERE (? IS NULL OR uid=?) AND (? IS NULL OR seq<?)
              AND instr(action,?)>0 ORDER BY seq DESC LIMIT ?""",(uid,uid,before,before,action,max(1,min(limit,200))))
