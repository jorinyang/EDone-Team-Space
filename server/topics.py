"""Shared topic canvases. A visual relationship never grants access or starts an injection."""
from .core import *
from . import handoffs as h

TopicName=Annotated[str,Field(min_length=1,max_length=64)]
Purpose=Annotated[str,Field(max_length=360)]
Relation=Annotated[str,Field(min_length=1,max_length=28)]
BASE_QUERY="""SELECT t.*,u.name author FROM topics t JOIN users u ON u.id=t.owner"""
VISIBLE=""" FROM topic_cards p JOIN sessions s ON s.id=p.session AND s.withdrawn=0
 JOIN users u ON u.id=s.owner AND u.active=1 JOIN revisions r ON r.session=s.id AND r.version=s.published
 WHERE (s.kind!='minutes' OR :minutes)"""
def browse(c):
    c.need("session.list")
    return dict(minutes=c.can("minutes.read") and c.can("minutes.list"))

def inspect(c,id,include_archived=False):
    c.need("topic.list")
    browse(c)
    t=found(one(c.db,BASE_QUERY+" WHERE t.id=?",(id,)))
    t["mine"]=t["owner"]==c.uid
    t["manage"]=c.admin or t["mine"]
    require(not t["archived"] or (include_archived and t["manage"]),"该主题已归档或不可见",404)
    return t

def changing(c,id,revision):
    c.need("topic.get")
    t=inspect(c,id)
    check_version(t,revision)
    return t

def touch(c,t,**fields):
    updated=now()
    update(c.db,"topics",t["id"],dict(fields,revision=t["revision"]+1,updated=updated))
    return dict(id=t["id"],revision=t["revision"]+1,updated=updated)

def unique(c,name,purpose,id=""):
    h.confidential(name+"\n"+purpose)
    require(not scalar(c.db,"SELECT 1 FROM topics WHERE name=? COLLATE NOCASE AND id!=? AND archived=0",(name,id)),
            "已有同名主题，请打开现有画布或更换名称",409)

@tool("topic.list","按主题名、共创目标、发起人或已披露的卡片标题查询团队主题画布。归档仅发起人或网页管理员可查。")
def list_topics(c,q:Query="",limit:Limit=24,offset:Offset=0,archived:bool=False):
    args=dict(browse(c),q=q,uid=c.uid,admin=c.admin,a=archived,n=limit,o=offset)
    match=""" WHERE t.archived=:a AND (t.archived=0 OR t.owner=:uid OR :admin)
      AND (:q='' OR instr(lower(t.name||' '||t.purpose||' '||u.name),lower(:q))
       OR EXISTS(SELECT 1"""+VISIBLE+" AND p.topic=t.id AND instr(lower(r.title),lower(:q))))"
    items=rows(c.db,BASE_QUERY+match+" ORDER BY t.updated DESC,t.rowid DESC LIMIT :n OFFSET :o",args)
    for t in items:
        t["mine"]=t["owner"]==c.uid
        t.update(one(c.db,"SELECT count(*) cards,count(DISTINCT s.owner) contributors"+VISIBLE+" AND p.topic=:id",dict(args,id=t["id"])))
    return dict(items=items,total=scalar(c.db,"SELECT count(*) FROM ("+BASE_QUERY+match+")",args))

@tool("topic.get","打开独立的主题画布。仅返回当前可读的团队版本与素材关系。关系线不会向任何 Agent 注入信息。")
def get_topic(c,id:Identifier):
    t=inspect(c,id)
    args=dict(browse(c),id=id)
    visible=rows(c.db,"SELECT s.*,u.name author,p.x,p.y,p.curator"+VISIBLE+" AND p.topic=:id ORDER BY p.added,p.rowid",args)
    cards=[];ids=set()
    preview=c.can("session.get")
    for s in visible:
        r=h.describe(c,s,team=True,can_preview=preview)
        for k in ("alias","device","parent"):r.pop(k,None)
        cards.append(dict(r,x=s["x"],y=s["y"],removable=t["manage"] or c.uid in (s["owner"],s["curator"])))
        ids.add(r["id"])
    edges=[]
    for e in rows(c.db,"SELECT * FROM topic_edges WHERE topic=?",(id,)):
        if {e["src"],e["dst"]}<=ids:
            edges.append(dict(src=e["src"],dst=e["dst"],label=e["label"],editable=t["manage"] or e["curator"]==c.uid))
    return dict(topic=t,items=cards,links=edges)

@tool("topic.create","创建独立的团队主题画布。名称和目标对团队可见，创建时不包含任何会话。",True)
def create(c,name:TopicName,purpose:Purpose=""):
    c.need("topic.get");c.need("topic.list");browse(c)
    unique(c,name,purpose)
    id=key("tp_")
    insert(c.db,"topics",dict(id=id,name=name,purpose=purpose,owner=c.uid,created=now(),updated=now()))
    return dict(id=id,revision=1)

@tool("topic.update","发起人修改主题与目标，或归档、恢复主题。不会改动来源、个人画布或已核准的引用。",True)
def change(c,id:Identifier,revision:Revision,name:TopicName,purpose:Purpose,archived:bool):
    t=inspect(c,id,True)
    require(t["manage"],"仅发起人或网页管理员可管理主题")
    check_version(t,revision)
    if not archived:unique(c,name,purpose,id)
    else:h.confidential(name+"\n"+purpose)
    return touch(c,t,name=name,purpose=purpose,archived=int(archived))

def card(c,sid):
    s=h.session(c,sid)
    require(s["published"] is not None,"请先核对内容并发布到团队看板",409)
    if s["kind"]=="minutes":c.need("minutes.list");c.need("minutes.read")
    return s

def empty_place(c,topic):
    places=rows(c.db,"SELECT x,y FROM topic_cards WHERE topic=?",(topic,))
    for i in range(4*len(places)+1):
        x=i%3*364;y=i//3*262
        if not any(abs(p["x"]-x)<306 and abs(p["y"]-y)<228 for p in places):return x,y
    return 0,0

@tool("topic.place","将指定团队公开版加入主题或调整位置。省略坐标自动排布。remove 仅移出此主题，移除涉及的主题关系。",True)
def place(c,id:Identifier,revision:Revision,session_id:Identifier,version:Revision,
          x:h.Coord|None=None,y:h.Coord|None=None,remove:bool=False):
    t=changing(c,id,revision)
    s=card(c,session_id)
    require(s["published"]==version,"公开版本已变更，请刷新后重新核对",409)
    require((x is None)==(y is None),"请同时提供 x 和 y",422)
    prev=one(c.db,"SELECT * FROM topic_cards WHERE topic=? AND session=?",(id,session_id))
    if remove:
        found(prev)
        require(t["manage"] or c.uid in (s["owner"],prev["curator"]),"仅添加人、来源作者或主题管理员可移出")
        c.db.execute("DELETE FROM topic_cards WHERE topic=? AND session=?",(id,session_id))
    elif prev:
        require(x is not None,"该卡片已在此主题中",409)
        c.db.execute("UPDATE topic_cards SET x=?,y=? WHERE topic=? AND session=?",(x,y,id,session_id))
    else:
        require(scalar(c.db,"SELECT count(*) FROM topic_cards WHERE topic=?",(id,))<240,"该主题已满 240 张，请按子题拆分",409)
        if x is None:x,y=empty_place(c,id)
        insert(c.db,"topic_cards",dict(topic=id,session=session_id,x=x,y=y,curator=c.uid,added=now()))
    return dict(touch(c,t),session_id=session_id,x=x,y=y,removed=remove)

@tool("topic.relate","在同一主题的两张卡片间标注有方向的素材关系。remove 可撤销该关系。仅作团队说明，不会创建个人上下文引用。",True)
def relate(c,id:Identifier,revision:Revision,source:Identifier,target:Identifier,label:Relation="提供依据",remove:bool=False):
    t=changing(c,id,revision)
    require(source!=target,"请连接不同的卡片",422)
    h.confidential(label)
    for sid in [source,target]:
        card(c,sid)
        found(scalar(c.db,"SELECT 1 FROM topic_cards WHERE topic=? AND session=?",(id,sid)),"请先将两张卡片加入同一主题")
    existing=one(c.db,"SELECT * FROM topic_edges WHERE topic=? AND src=? AND dst=?",(id,source,target))
    if existing:
        require(t["manage"] or existing["curator"]==c.uid,"仅标注人或主题管理员可修改关系")
        c.db.execute("DELETE FROM topic_edges WHERE topic=? AND src=? AND dst=?",(id,source,target))
    elif remove:raise Problem(404,"未找到该主题关系")
    if not remove:
        require(scalar(c.db,"SELECT count(*) FROM topic_edges WHERE topic=?",(id,))<600,"关系过多，请拆分主题",409)
        insert(c.db,"topic_edges",dict(topic=id,src=source,dst=target,label=label,curator=c.uid))
    return touch(c,t)
