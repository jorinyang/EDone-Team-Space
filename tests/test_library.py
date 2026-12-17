"""Snapshot variants and their authorization boundaries, without any real documents."""
import json
from conftest import *
from test_access import client,browser
from server import access

def test_docx_variants_are_version_bound_and_checked(users,tmp_path):
    _,member,_=users
    db=member.db
    db.execute("ATTACH DATABASE ':memory:' AS kb")
    db.execute("CREATE TABLE kb.docs (id TEXT, name TEXT, format TEXT, original_format TEXT, sha TEXT, size INTEGER, restricted INTEGER, thumb INTEGER)")
    src=C.digest("text")
    db.execute("INSERT INTO kb.docs VALUES ('doc1','线上教案','md','adoc',?,4,0,0)",(src,))
    folder=tmp_path/'office'
    folder.mkdir()
    path=folder/'doc1.docx'
    path.write_bytes(b'example')
    manifest={"doc1":dict(sha=C.digest(b'example'),source_sha=src,bytes=7,review=[])}
    def flush():
        (folder/"manifest.json").write_text(C.dump(manifest),encoding="utf8")
    flush()
    q=call(member,"kb.download",id="doc1",variant="docx")
    assert q['url'].endswith('files/office/doc1') and q['name']=='线上教案.docx'
    # Test the HTTP path using an independent file-backed catalog, like production.
    db.execute("DETACH DATABASE kb")
    (tmp_path/"knowledge").mkdir()
    with sqlite3.connect(tmp_path/'knowledge/catalog.sqlite') as k:
        k.execute("CREATE TABLE docs (id TEXT, name TEXT, format TEXT, original_format TEXT, sha TEXT, size INTEGER, restricted INTEGER, thumb INTEGER)")
        k.execute("INSERT INTO docs VALUES ('doc1','线上教案','md','adoc',?,4,0,0)",(src,))
        k.execute("INSERT INTO docs VALUES ('doc2','测试文件','md','adoc',?,4,1,0)",(src,))
    k.close()
    sess=browser(member,'kb')
    file='/files/office/doc1'
    assert client('kb').get(file).status_code==401
    r=sess.get(file)
    assert r.status_code==200 and r.content==b'example' and r.headers['X-SHA256']==C.digest(r.content)
    assert sess.get('/files/office/doc2').status_code==404
    api=client("api")
    read=access.issue(member,"查看正文",["kb.read"],2)
    api.headers.update({"Authorization":"Bearer "+read['token']})
    assert api.get(file).status_code==403
    full=access.issue(member,"下载教案",["kb.download"],2)
    api.headers.update({"Authorization":"Bearer "+full['token']})
    assert api.get(file).status_code==200
    path.write_bytes(b'changed')
    assert sess.get(file).status_code==503
    manifest["doc1"]["source_sha"]="other-version";flush()
    assert sess.get(file).status_code==404
    manifest["doc1"].update(source_sha=src,review=['external']);flush()
    assert sess.get(file).status_code==404

def test_catalog_rebuild_preserves_meetings_and_marks_image_captions(tmp_path):
    from pipeline import catalog
    notes={"b"*64:dict(format="png",caption="示例教室里放着三把蓝色椅子。")}
    h=next(iter(notes))
    evidence=tmp_path/"evidence"
    (evidence/"text").mkdir(parents=True)
    row=dict(id="doc1",name="图片",format=notes[h]["format"],sha=h,updated=123,path=["资料库"],size=10,
             source="https://alidocs.dingtalk.com/",original_format=notes[h]["format"],restricted=0,thumb=0)
    def put(file,val):file.write_text(catalog.join(val),encoding="utf8")
    put(evidence/'catalog.json',[row])
    put(evidence/'text'/(h+'.json'),dict(chars=0,sha=h,phase="ocr",sections=[]))
    put(evidence/'visual_notes.json',notes)
    put(evidence/'abilities.json',{})
    put(evidence/'quarantine.json',[])
    out=tmp_path/"knowledge"
    meeting=out/"index"/"听记"/"m_example-v1.md"
    meeting.parent.mkdir(parents=True)
    meeting.write_text("会议记录",encoding="utf8")
    catalog.compile(evidence,out)
    f=out/"index"/"方法论"/"doc1.md"
    assert notes[h]["caption"] in f.read_text(encoding="utf8")
    assert "图像说明" in f.read_text(encoding="utf8")
    put(evidence/'catalog.json',[dict(row,restricted=1)])
    catalog.compile(evidence,out)
    assert notes[h]["caption"] not in f.read_text(encoding="utf8")
    assert meeting.read_text(encoding="utf8")=="会议记录"
    put(evidence/'catalog.json',[dict(row,name="案例集")])
    catalog.compile(evidence,out)
    assert not f.exists()
    assert meeting.read_text(encoding="utf8")=="会议记录"
    assert (out/"index"/"案例"/"doc1.md").exists()

def test_check_source_rejects_withdrawn_and_short_records(users):
    owner,reader,_=users
    r=call(owner,"minutes.publish",title="试讲复盘",source="test_review_one",summary="仅供内部教学复盘",confirm_team=True)
    sid=r["id"]
    assert call(reader,"kb.check",id=sid,category="听记")["total"]==6
    with pytest.raises(C.Problem):call(reader,"kb.check",id=sid,category="课程")
    with pytest.raises(C.Problem):call(reader,"kb.check",id=sid,min_chars=100)
    assert call(reader,"kb.check",id=sid,min_chars=100,strict=False)["failed"]==["正文可定位"]
    call(owner,"minutes.withdraw",id=sid,version=1)
    with pytest.raises(C.Problem):call(reader,"kb.check",id=sid,strict=False)
