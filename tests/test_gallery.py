"""Demonstrate the private draft, team edition and independent guest page with synthetic material only."""
from conftest import *
from test_access import client,browser
from server import gallery,exhibits,auth

@pytest.fixture
def library(users,tmp_path):
    path=tmp_path/'knowledge';path.mkdir()
    db=sqlite3.connect(path/'catalog.sqlite')
    db.executescript("""
    CREATE TABLE docs(id TEXT PRIMARY KEY,sha TEXT,restricted INTEGER,name TEXT,category TEXT,excerpt TEXT);
    CREATE TABLE passages(sha TEXT,part INTEGER,label TEXT,content TEXT);
    CREATE TABLE cases(id TEXT PRIMARY KEY,position INTEGER,source_id TEXT,title TEXT,company TEXT,kind TEXT,industry TEXT,
        role TEXT,stage TEXT,summary TEXT,featured TEXT,boundary TEXT,body TEXT);
    INSERT INTO docs VALUES ('d_test_a','sig1',0,'课前准备.md','课程','课前培训');
    INSERT INTO docs VALUES ('d_test_b','sig2',1,'未脱敏.md','课程','限制内容');
    INSERT INTO passages VALUES ('sig1',1,'引入','从业务目标开始。');
    INSERT INTO passages VALUES ('sig1',2,'练习','| 对外使用 | 仅限模拟 |
讲师引导同学提出自己的问题。展示每位学员的解题清单。');
    INSERT INTO cases VALUES ('c01',1,'d_test_a','练习流程','测试公司','场景实践','教学','教师','原型','三步完成','精选说明','内部限定','### 任务链
1. 明确目标
2. 分组作答
3. 反馈意见
### 已有证据
内部资料');
    """)
    db.commit();db.close()
    users[0].db.execute("ATTACH DATABASE ? AS kb",((path/'catalog.sqlite').resolve().as_uri()+"?mode=ro&immutable=1",))
    return users

body=dict(title="教学方案",summary="三步完成课堂练习",body="### 工作流程\n1. 阅读\n2. 实践\n3. 讲评",boundary="仅限教学")
guest=dict(title="分组练习",category="课堂设计",introduction="课堂练习演示页",challenge="需要收集每个人的问题。",
           steps=["单独出题","小组解答"],review="教师讲评",outcome="同学可以看到上一次解答。",note="教学模拟")
code="ab01pT38kc8194b6"

def exhibit_request(c,id,**kw):
    r=call(c,"case.read",id=id)
    args=dict(id=id,page=guest,code=code,authorized=True,redacted=True,reason="模拟数据可展示")
    if r.get("item_tag"):args["item_tag"]=r["item_tag"]
    return {**args,**kw}

def fail(status,c,action,**args):
    with pytest.raises(C.Problem) as e:call(c,action,**args)
    assert e.value.status==status

def test_convert_once_edit_restore_and_private_scope(library):
    admin,a,b=library
    fail(403,admin,"case.convert",source_id="d_test_b")
    fail(404,b,"case.convert",source_id="d_test_a",part=99)
    r=call(a,"case.convert",source_id="d_test_a",part=2)
    id=r["id"]
    again=call(a,"case.convert",source_id="d_test_a",part=2)
    assert id==again["id"] and again["reused"] and "?draft=1" in again["detail"]
    assert call(a,"case.list",mine=True)["total"]==1 and call(b,"case.list",mine=True)["total"]==0
    for person in (b,admin,C.Context(a.db,a.user,"loop")):fail(404,person,"case.read",id=id)
    f=call(a,"case.read",id=id)
    assert "仅限模拟" in f["boundary"] and "解题清单" in f["body"] and "业务目标" not in f["body"]
    call(a,"case.update",id=id,version=1,content=body)
    fail(409,a,"case.update",id=id,version=1,content=body)
    fail(422,a,"case.publish",id=id,version=2,confirm_team=False)
    fail(409,a,"case.publish",id=id,version=1,confirm_team=True)
    call(a,"case.publish",id=id,version=2,confirm_team=True)
    fail(409,a,"case.archive",id=id,version=2)
    call(a,"case.update",id=id,version=2,content={**body,"title":"我的未公开草稿"})
    assert call(a,"case.read",id=id)["title"]==body["title"]
    assert call(a,"case.read",id=id,draft=True)["version"]==3
    assert call(a,"case.read",id=id,version=1)["version"]==1
    assert call(b,"case.read",id=id)["version"]==2 and "latest" not in call(b,"case.read",id=id)
    fail(404,b,"case.read",id=id,draft=True)
    fail(404,admin,"case.read",id=id,version=3)
    fail(404,b,"case.update",id=id,version=3,content=body)
    assert call(b,"case.list",q="未公开")["total"]==0
    assert call(b,"case.list",q="三步 教学")["total"]==2
    assert call(b,"case.list",role="教师",industry="教学",featured=True)["items"][0]["poster"]["steps"]==["明确目标","分组作答","反馈意见"]
    narrow=C.Context(b.db,b.user,"mcp",scopes=["case.read","case.list"])
    assert call(narrow,"case.list")["total"]==1
    fail(403,narrow,"case.read",id=id)
    call(a,"case.withdraw",id=id,version=2)
    fail(404,b,"case.read",id=id)
    call(a,"case.archive",id=id,version=3)
    assert call(a,"case.list",mine=True)["total"]==0
    assert call(a,"case.convert",source_id="d_test_a",part=2)["id"]!=id

def test_separate_manuscript_gated_html_export_and_revocation(library):
    admin,member,ed=library
    args=exhibit_request(ed,"c01",page={**guest,"title":"<script>window.location=''</script>"})
    fail(403,member,"case.exhibit",**args)
    fail(403,C.Context(ed.db,ed.user,"mcp"),"case.exhibit",**args)
    for k in ("authorized","redacted"):fail(422,ed,"case.exhibit",**{**args,k:False})
    fail(422,ed,"case.exhibit",**{**args,"code":None})
    fail(422,ed,"case.exhibit",**{**args,"page":dict(guest,note="请看 https://example.test")})
    fail(409,ed,"case.exhibit",**{**args,"item_tag":"0"*64})
    result=C.dispatch(ed,"case.exhibit",args,"test-case-replay")
    assert result==C.dispatch(ed,"case.exhibit",args,"test-case-replay")
    id=result["id"]
    assert code not in C.dump(result)
    for table in ("audit","dedup","case_exhibits"):
        assert code not in C.dump(C.rows(ed.db,"SELECT * FROM "+table))
    path="/show/"+id
    www=client("case")
    assert client("work").get(path).status_code==404
    gate=www.get(path)
    assert gate.status_code==200 and "访问码" in gate.text and "课" not in gate.text
    assert '<meta name="referrer" content="same-origin">' in gate.text
    assert www.post(path,data=dict(code=code),headers={"Origin":"null"}).status_code==403
    assert www.post(path,data=dict(code="wrongnotwork")).status_code==403
    assert www.post(path,data=dict(code=code),headers={"Origin":"https://invalid.test"}).status_code==403
    resp=www.post(path,data=dict(code=code),headers={"Origin":"https://case.team.example.test"})
    assert 'name="referrer"' not in resp.text
    assert resp.status_code==200 and guest["introduction"] in resp.text
    assert "no-store" in resp.headers["cache-control"] and "default-src 'none'" in resp.headers["Content-Security-Policy"]
    assert '<script>' not in resp.text and "&lt;script&gt;" in resp.text
    for marker in ["内部资料","测试公司","d_test_a","模拟数据可展示","内部限定",code,ed.uid]:
        assert marker not in resp.text
    assert call(ed,"case.exhibits")["items"][0]["views"]==1
    assert call(member,"case.exhibits")["total"]==0
    export="/files/exhibit/"+id
    assert www.get(export).status_code==401
    assert browser(member,"case").get(export).status_code==403
    doc=browser(ed,"case").get(export)
    assert "attachment" in doc.headers["Content-Disposition"] and doc.content==resp.content
    fail(403,member,"case.unshare",id=id)
    call(admin,"case.unshare",id=id)
    assert www.get(path).status_code==www.post(path,data=dict(code=code)).status_code==404
    assert not call(ed,"case.exhibits")["items"][0]["active"]

def open_copy(c,id):
    return call(c,"case.exhibit",**exhibit_request(c,id,code=None,public_link=True))

def test_unguarded_only_when_explicit_and_invalidation(library):
    admin,member,ed=library
    r=open_copy(ed,"c01")
    b=client("case")
    assert guest["title"] in b.get(r["url"]).text
    ed.db.execute("UPDATE users SET active=0 WHERE id=?",(ed.uid,))
    assert b.get(r["url"]).status_code==404
    ed.db.execute("UPDATE users SET active=1 WHERE id=?",(ed.uid,))
    ed.db.execute("UPDATE case_exhibits SET expires=1")
    assert b.get(r["url"]).status_code==404
    cid=call(member,"case.convert",source_id="d_test_a")["id"]
    call(member,"case.publish",id=cid,version=1,confirm_team=True)
    link=open_copy(ed,cid)["url"]
    call(member,"case.update",id=cid,version=1,content=body)
    assert b.get(link).status_code==200
    call(member,"case.publish",id=cid,version=2,confirm_team=True)
    assert b.get(link).status_code==404
    link=open_copy(ed,cid)["url"]
    call(member,"case.withdraw",id=cid,version=2)
    assert b.get(link).status_code==404

def test_meeting_to_case_revokes_downstream_on_minutes_change(users):
    admin,member,ed=users
    entry=dict(source="DING_RECORD_TEST",title="测试听记",summary="讨论备课资料",confirm_team=True)
    sid=call(member,"minutes.publish",**entry)["id"]
    id=call(ed,"case.convert",source_id=sid)["id"]
    call(ed,"case.publish",id=id,version=1,confirm_team=True)
    link=open_copy(ed,id)["url"]
    web=client("case")
    assert web.get(link).status_code==200
    call(member,"minutes.publish",**{**entry,"summary":"更新后的纪要","version":1})
    assert web.get(link).status_code==404
    fail(404,ed,"case.read",id=id)
    assert call(admin,"case.list")["total"]==0
    new=call(ed,"case.convert",source_id=sid)["id"]
    assert new!=id
    call(ed,"case.publish",id=new,version=1,confirm_team=True)
    newlink=open_copy(ed,new)["url"]
    call(member,"minutes.withdraw",id=sid,version=2)
    assert web.get(newlink).status_code==404 and call(ed,"case.list",mine=True)["total"]==0


def test_disabling_role_never_resurrects_links(library):
    from server import access
    admin,_,ed=library
    r=open_copy(ed,"c01")
    get=lambda:client('case').get(r["url"]).status_code
    assert get()==200
    for role in ("member","editor"):
        access.manage(admin,ed.uid,access.SetUser(active=True,role=role,grants={}))
        assert get()==404
    assert call(admin,"case.exhibits")["items"][0]["revoked"]


@pytest.mark.parametrize('fragment', [
    '来源D_TEST_A节选',    # The current source, regardless of casing or adjacent CJK characters.
    '听记m_' + 'a' * 20 + '原文',
    '案例CS_' + '0a' * 10,
    '新文档kd_' + '1b' * 10,
    '续接s_' + 'f' * 20,
    '来源doc_' + 'abc123' * 3,
    '能力skill_' + 'f1' * 10,
])
def test_guest_copy_never_includes_internal_ids(library,fragment):
    editor,_,_=library
    args=exhibit_request(editor,"c01")
    for part in (dict(title=fragment),dict(steps=['初稿',fragment]),dict(note=fragment)):
        fail(422,editor,"case.exhibit",**{**args,"page":dict(guest,**part)})
    assert not C.scalar(editor.db,"SELECT count(*) FROM case_exhibits")


def test_guest_copy_keeps_ordinary_numbers_and_text(library):
    editor,_,_=library
    page=dict(guest,steps=["登记 036 号作品","按工作单 ref_s_示例 记录版本"])
    result=call(editor,"case.exhibit",**exhibit_request(editor,"c01",page=page))
    assert result["active"]


@pytest.mark.parametrize("withdraw",[False,True])
def test_contributor_revocation_does_not_revive_third_party_exhibit(users,withdraw):
    from server import access
    from test_contributions import prepare,submit
    admin,author,editor=users
    def make(owner,body):
        up=prepare(owner,"对照清单.md",body.encode())
        doc=submit(owner,up,license="允许团队复用")
        cid=call(editor,"case.convert",source_id=doc["id"])["id"]
        call(editor,"case.publish",id=cid,version=1,confirm_team=True)
        return doc["id"],cid,open_copy(admin,cid)
    did,cid,live=make(author,"个人提供给项目组的材料")
    _,_,unrelated=make(author if withdraw else admin,"不受影响的其他材料")
    web=client("case")
    assert web.get(live["url"]).status_code==200
    if withdraw:
        call(author,"kb.withdraw",id=did,confirm=True)
    else:
        for active in (False,True):
            access.manage(admin,author.uid,access.SetUser(active=active,role=author.user["role"],grants={}))
            assert web.get(live["url"]).status_code==404
            assert web.get(unrelated["url"]).status_code==200
    assert web.get(live["url"]).status_code==404
    assert web.get(unrelated["url"]).status_code==200
    assert call(admin,"case.exhibits",item=cid)["items"][0]["revoked"]
    if not withdraw:
        new=open_copy(admin,cid)
        assert new["url"]!=live["url"] and web.get(new["url"]).status_code==200
