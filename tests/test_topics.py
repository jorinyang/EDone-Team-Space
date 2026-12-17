"""Multi-member disclosure, withdrawal and immutable file access tests."""
import base64
import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from conftest import C,call
from server import access,materials
from server.app import app

def share(c,title):
    s=call(c,"session.register",title=title,body="交付依据 · "+title)
    call(c,"session.publish",id=s["id"],version=1,confirm_team=True)
    return s["id"]

def add(c,t,r,s,**kwargs):
    return call(c,"topic.place",id=t,revision=r,session_id=s,version=1,**kwargs)

def test_independent_layouts_shared_versions_and_withdrawal(users):
    _,a,b=users
    private=call(a,"session.register",title="仅个人",body="私有")["id"]
    x=share(a,"客户访谈");y=share(b,"交付方案")
    t=call(a,"topic.create",name="咨询交付",purpose="验证访谈与假设")["id"]
    other=call(b,"topic.create",name="第二版")["id"]
    with pytest.raises(C.Problem):add(a,t,1,private)
    with pytest.raises(C.Problem):add(b,t,1,private)
    assert add(b,t,1,x)["x"]==0
    with pytest.raises(C.Problem) as stale:add(a,t,1,y)
    assert stale.value.status==409
    add(a,t,2,y);add(a,other,1,x,x=12,y=42)
    assert call(b,"topic.list",q="客户访谈")["total"]==2
    call(b,"topic.relate",id=t,revision=3,source=x,target=y,label="范围依据")
    assert not call(b,"context.inbox",target=y)["active"]
    call(a,"session.update",id=x,version=1,title="个人未公开新版",body="未披露的新报价")
    graph=call(b,"topic.get",id=t)
    assert graph["links"][0]["label"]=="范围依据"
    assert "未披露" not in str(graph) and "未公开" not in str(graph)
    assert call(a,"topic.get",id=t)["items"][0]["version"]==1
    assert not call(a,"topic.list",q="未公开")["items"]
    assert call(a,"topic.get",id=other)["items"][0]["x"]==12
    assert any(v["id"]==x and v["x"]==0 for v in graph["items"])
    e=call(b,"context.attach",source=x,target=y,version=1)
    add(b,t,4,x,x=35,y=-70)
    add(a,other,2,x,remove=True)
    assert not call(a,"topic.get",id=other)["items"]
    assert call(b,"context.inbox",target=y)["active"][0]["id"]==e["id"]
    call(a,"session.unpublish",id=x)
    assert not call(b,"context.inbox",target=y)["active"]
    g=call(b,"topic.get",id=t)
    assert not g["links"] and len(g["items"])==1 and g["topic"]["revision"]==6
    call(a,"session.publish",id=x,version=2,confirm_team=True)
    assert len(call(a,"topic.get",id=t)["items"])==1

def test_topic_permissions_archive_and_minutes(users):
    admin,a,b=users
    t=call(a,"topic.create",name="证据")["id"]
    m=call(b,"minutes.publish",source="DEMO_TOPIC_001",title="访谈纪要",summary="原始访谈结论",confirm_team=True)
    add(b,t,1,m["id"])
    args=dict(id=t,revision=2,name="归档",purpose="",archived=True)
    with pytest.raises(C.Problem):call(b,"topic.update",**args)
    limited=C.Context(b.db,b.user,channel="mcp",scopes=["topic.list","session.list","session.get","topic.get"])
    assert not call(limited,"topic.get",id=t)["items"]
    assert not call(limited,"topic.list",q="访谈纪要")["items"]
    assert call(limited,"topic.list")["items"][0]["cards"]==0
    with pytest.raises(C.Problem):call(C.Context(b.db,b.user,scopes=["topic.list"]),"topic.list")
    call(a,"topic.update",**args)
    assert not call(b,"topic.list",archived=True)["items"]
    assert call(a,"topic.list",archived=True)["items"][0]["id"]==t
    with pytest.raises(C.Problem):call(b,"topic.get",id=t)
    call(a,"topic.update",**dict(args,revision=3,archived=False))
    assert call(b,"topic.get",id=t)["items"][0]["kind"]=="minutes"
    call(b,"minutes.withdraw",id=m["id"],version=1)
    assert not call(a,"topic.get",id=t)["items"]

def test_file_original_requires_published_version_and_scopes(users):
    _,a,b=users
    data="项目交接说明".encode()
    source=dict(filename="项目原始材料.txt",title="访谈附件",body="请核对原件中的交付范围",data_base64=base64.b64encode(data).decode())
    sid=call(a,"material.upload",**source)["id"]
    assert call(a,"session.get",id=sid)["material"]["size"]==len(data)
    with pytest.raises(C.Problem):call(b,"material.download",id=sid)
    call(a,"session.publish",id=sid,version=1,confirm_team=True)
    limited=C.Context(b.db,b.user,channel="mcp",scopes=["session.get"])
    assert not call(limited,"session.get",id=sid)["material"].get("url")
    token=access.issue(b,"附件演示",["session.get","material.download"],1)["token"]
    client=TestClient(app,base_url="https://api.team.example.test",headers={"Authorization":"Bearer "+token})
    path="/files/material/"+sid
    result=client.get(path)
    assert result.status_code==200 and result.content==data and result.headers["X-SHA256"]==C.digest(data)
    assert "attachment" in result.headers["content-disposition"]
    call(a,"session.unpublish",id=sid)
    assert client.get(path).status_code==404
    materials.path(sid,C.digest(data)).write_bytes(b"tamper")
    with pytest.raises(C.Problem):call(a,"material.download",id=sid)

def test_file_input_validation(users):
    a=users[1]
    for filename in ("../test.pdf","a.exe","doc.docx","a.pdf","a\x00.txt","a\u202e.txt","x.svg"):
        with pytest.raises(C.Problem):call(a,"material.upload",title="测试",filename=filename,body="示例",data_base64="YQ==")
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w") as z:
        z.writestr("[Content_Types].xml","ok");z.writestr("word/document.xml","ok");z.writestr("word/vbaProject.bin",b"macro")
    with pytest.raises(C.Problem):materials.check_file("文件.docx",f.getvalue())

def test_knowledge_draft_has_pinned_source_and_no_implicit_write(users):
    admin,member,editor=users;db=editor.db
    db.execute("ATTACH ':memory:' AS kb")
    db.execute("CREATE TABLE kb.docs (id TEXT,name TEXT,format TEXT,sha TEXT,restricted INTEGER)")
    db.execute("CREATE TABLE kb.passages (sha TEXT,part INTEGER,label TEXT,content TEXT)")
    db.execute("INSERT INTO kb.docs VALUES('d','物料核对表','pdf','f',0),('r','限阅','pdf','f',1)")
    db.execute("INSERT INTO kb.passages VALUES('f',1,'第 7 页','每行需核对物料数量和批次。缺失记录请交负责人确认。')")
    draft=call(editor,"spec.from_knowledge",id="d")["draft"]
    assert "每行需核对" in draft["rules"] and not call(member,"spec.list")["items"]
    assert all(not C.TOOLS[t].write for t in draft["allowed"])
    with pytest.raises(C.Problem):call(admin,"spec.from_knowledge",id="r")
    with pytest.raises(C.Problem):call(member,"spec.save",**draft)
    with pytest.raises(C.Problem):call(editor,"spec.save",**dict(draft,source=dict(draft["source"],fingerprint="0"*64)))
    result=call(editor,"spec.save",**draft)
    s=call(member,"spec.list")["items"][0]
    assert s["origin"]["doc"]=="d" and s["origin"]["label"]=="第 7 页"
    assert s["id"]==result["id"]
    db.execute("UPDATE kb.passages SET content='更新的审核要求'")
    with pytest.raises(C.Problem):call(editor,"spec.save",**draft)
    restricted=C.Context(editor.db,editor.user,scopes=["spec.from_knowledge","spec.list"])
    with pytest.raises(C.Problem):call(restricted,"spec.from_knowledge",id="d")
    assert not call(restricted,"spec.list")["items"][0].get("origin")


def test_mcp_visible_transcript_keeps_origins_across_clients(users):
    from test_bridge import Local
    from bridge import edone_history as h,edone_bridge as b
    _,a,z=users;writer=Local(a);reader=Local(z)
    rows=[
        dict(role="user",content="  先核对方案\r\n第二行\n"),
        dict(role="assistant",phase="commentary",content="我核对了前序日程，发现一处改期。"),
        dict(role="assistant",channel="analysis",content="hidden"),
        dict(role="assistant",phase="commentary",recipient="internal_tool",content="hidden"),
        dict(role="assistant",content="  交付草稿\n- 复核范围\n"),
        dict(role="user",content="  只更正日期。"),
        dict(role="assistant",channel="commentary",content="已修正交付日。"),
        dict(role="assistant",content="已完成。"),
        dict(role="assistant",content="已完成。")]
    p,stats=h.import_visible(rows,[2])
    assert (stats["input_count"],stats["correction_count"],stats["output_count"],stats["milestone_count"])==(2,1,3,2)
    assert stats["ignored"]==2 and stats["duplicates"]==0
    source=dict(title="项目交接",agent="DeepSeek Harness",device="项目笔记本",process=p)
    for patch in ({"device":"Web"},{"agent":"EDone"},{"process":{**p,"output_count":1}},
                  {"process":{k:v for k,v in p.items() if k!="milestone_count"}},{"process":None,"body":"摘要"},
                  {"process":dict(input_count=1,correction_count=0,output_count=0,milestone_count=0,
                                events=[dict(kind="user",text="核对"),dict(kind="result",text="结果摘要")])}):
        with pytest.raises(b.BridgeError):writer.call("session.register",**{**source,**patch})
    sid=writer.call("session.register",**source)["id"]
    writer.call("session.publish",id=sid,version=1,confirm_team=True)
    t=call(z,"topic.create",name="共享交付")["id"]
    add(z,t,1,sid)
    page=reader.call("session.list",scope="team")
    assert page["preview_only"] and page["items"][0]["agent"]=="DeepSeek Harness"
    assert page["items"][0]["author"]==a.user["name"]
    assert call(z,"topic.get",id=t)["items"][0]["agent"]=="DeepSeek Harness"
    offset=0;merged={}
    while offset is not None:
        v=reader.call("session.get",id=sid,version=1,view="events",offset=offset,limit=9)
        assert v["record_quality"]=="original_events" and v["device"]=="项目笔记本"
        for e in v["events"]:
            old=merged.get(e["seq"],"")
            assert len(old)==e["offset"]
            merged[e["seq"]]=old+e["text"]
        offset=v["next"]
    assert list(merged.values())==[x["content"] for x in rows if x["content"]!="hidden"]
    p2,_=h.import_visible([dict(role="user",content="确认"),dict(role="assistant",content="已核验最新交付记录。")])
    writer.call("session.update",id=sid,version=1,title="最新记录",process=p2,agent="WorkBuddy",device="工作站")
    assert writer.call("session.get",id=sid)["agent"]=="WorkBuddy"
    assert reader.call("session.get",id=sid)["agent"]=="DeepSeek Harness"
    writer.call("session.publish",id=sid,version=2,confirm_team=True)
    assert call(z,"topic.get",id=t)["items"][0]["agent"]=="WorkBuddy"
    v2=reader.call("session.get",id=sid,view="events")
    assert v2["origin"]["start_seq"]==8 and v2["record_quality"]=="original_events"
    assert [(b["agent"],b["device"],b["start_seq"],b["end_seq"]) for b in v2["sources"]]==[("DeepSeek Harness","项目笔记本",1,7),("WorkBuddy","工作站",8,9)]
    assert [r["source_version"] for r in v2["events"]]==[1]*7+[2]*2
    assert not reader.call("session.list",q="DeepSeek")["items"]
    assert reader.call("session.list",q="workbuddy")["total"]==1
    assert len(writer.call("session.get",id=sid,version=1,view="events")["sources"])==1
    for name in ("session.register","session.update","material.upload"):
        schema=C.TOOLS[name].mcp()["inputSchema"]
        assert {"agent","device"}<=set(schema["required"])
        if name.startswith("session."):
            assert {"output_count","milestone_count"}<=set(schema["$defs"]["Process"]["required"])

def test_legacy_evidence_is_not_upgraded_into_a_transcript(users):
    _,a,z=users
    sid=call(a,"session.register",title="旧版",process=dict(input_count=1,correction_count=0,
              events=[dict(kind="user",text="原话"),dict(kind="result",text="旧摘要")]))["id"]
    a.db.execute("DELETE FROM session_sources WHERE session=?",(sid,))
    original=call(a,"session.get",id=sid,view="events")
    assert original["notice"] and original["record_quality"]=="no_original_output"
    assert original["agent"]=="来源未记录" and original["process"]["output_count"]==0


@pytest.mark.parametrize("agent",["Codex","WorkBuddy","DeepSeek Harness","千问办公"])
def test_http_visible_roundtrip_with_two_identities(users,agent):
    from test_discovery import api,rpc,ok,call_route
    from bridge import edone_history as h
    _,author,recipient=users
    send,_=api(author);read,_=api(recipient)
    for client in (send,read):
        assert rpc(client,"initialize",dict(protocolVersion="2025-03-26",capabilities={},
            clientInfo={"name":agent,"version":"1.0"})).status_code==200
        assert rpc(client,"notifications/initialized",notify=True).status_code==202
        assert len(rpc(client,"tools/list").json()["result"]["tools"])==4
        assert "session.get" in C.dump(ok(client,"edone.catalog",{"group":"session"}))
    def execute(client,tool,fail=False,**args):
        d=ok(client,"edone.describe",{"name":tool})
        p={"name":tool,"schema_id":d["schema_id"],"arguments":args}
        if fail:
            assert call_route(client,d["invoke"],p)["isError"]
        else:return ok(client,d["invoke"],p)
    events=[
        ("user","  请查交付进度。\r\n保留批次。  "),
        ("milestone","已比对两份明细。\n一笔未签收 📦"),
        ("correction","按签收单复核。"),
        ("correction","按签收单复核。"),
        ("milestone","已将缺少签收单的一笔标成待核。"),
        ("assistant","交付表已完成。\n\n"+("批次 001 🎯 · 负责人待核\n"*25)+"  "),
        ("result","交付表一份")]
    p=dict(events=[dict(kind=k,text=t) for k,t in events],input_count=3,correction_count=2,output_count=1,milestone_count=2)
    args=dict(title="复核交付",agent=agent,device="复核终端")
    execute(send,"session.register",fail=True,body="只有摘要",**args)
    result=execute(send,"session.register",process=p,**args)
    sid=result["id"]
    execute(read,"session.get",fail=True,id=sid)
    execute(send,"session.publish",id=sid,version=1,confirm_team=True)
    listing=execute(read,"session.list",scope="team")
    assert listing["preview_only"] and listing["items"][0]["agent"]==agent
    merged={};offset=0;pages=0
    while offset is not None:
        page=execute(read,"session.get",id=sid,version=1,view="events",offset=offset,limit=93)
        assert page["author"]==author.user["name"] and page["device"]=="复核终端"
        assert page["sources"][0]["agent"]==agent and page["record_quality"]=="original_events"
        for item in page["events"]:
            row=merged.setdefault(item["seq"],dict(kind=item["kind"],text=""))
            assert len(row["text"])==item["offset"]
            row["text"]+=item["text"]
        pages+=1
        assert pages<20
        offset=page["next"]
    assert pages>1 and list(merged.values())==p["events"]
    assert C.digest(h.render(list(merged.values())))==result["sha"]==page["sha"]
    execute(send,"session.unpublish",id=sid)
    execute(read,"session.get",fail=True,id=sid)


def test_upload_origin_follows_content_and_keeps_memory_private(users):
    from test_bridge import Local
    _,a,b=users
    x,y=Local(a),Local(b)
    origin=dict(agent="千问办公",device="项目工作站")
    for insert,read,params in [
        ("skill.upload","skill.manifest",dict(filename='SKILL.md',content='---\nname: order-demo\ndescription: 项目复核\n---\n按批次核对数量',confirm_team=True)),
        ("connector.publish","connector.get",dict(title="项目清单",endpoint="https://example.invalid/one",description="核对项目",instructions="凭个人授权读取",confirm_team=True)),
        ("memory.save","memory.read",dict(title="个人记录",body="先核对批次。")),
        ("minutes.publish","minutes.read",dict(title="项目确认",source="SAMPLE_UUID_123",transcript="三方核对样本",confirm_team=True))
    ]:
        from bridge.edone_bridge import BridgeError
        with pytest.raises(BridgeError):x.call(insert,**params)
        entry=x.call(insert,**params,**origin)
        if read=="memory.read":
            with pytest.raises(BridgeError):y.call(read,id=entry["id"])
        obj=(x if read=="memory.read" else y).call(read,id=entry["id"])
        src=(obj["skill"] if read=="skill.manifest" else obj)["origin"]
        assert src==dict(origin,channel="mcp")
