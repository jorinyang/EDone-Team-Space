from pathlib import Path
import sys
import pytest
from deployment import static_site as site

def test_static_html_and_secret_filter(tmp_path):
    src=tmp_path/"build"
    src.mkdir()
    (src/"index.html").write_text("<!doctype html><p>demo</p>",encoding='utf8')
    (src/'a.css').write_bytes(b'p{color:blue}')
    m=site.stage(src,tmp_path/"out",True)
    assert site.SPA in m['files']
    assert (tmp_path/"out"/site.SPA).read_bytes()==(src/"index.html").read_bytes()
    site.verify(tmp_path/"out",m)
    (src/'key.js').write_text('const token = "'+'x'*42+'"')
    with pytest.raises(ValueError):site.stage(src,tmp_path/"unsafe",False)
    (src/".env").write_text("redacted")
    with pytest.raises(ValueError):site.stage(src,tmp_path/"env",False)

@pytest.mark.skipif(sys.platform!='linux',reason="Linux renameat2 and nginx release path")
def test_rollback_preserves_foreign_content(tmp_path):
    sites=tmp_path/'public'/'sites';sites.mkdir(parents=True)
    s=tmp_path/'page.html'
    s.write_text("old")
    old=site.deploy(tmp_path,"trial",s)
    live=sites/'trial'/'index.html'
    assert live.read_text()=="old"
    s.write_text("new")
    new=site.deploy(tmp_path,"trial",s,True)
    assert old['release']!=new['release'] and live.read_text()=="new"
    assert (sites/"trial"/site.SPA).is_file()
    site.deploy(tmp_path,"trial",rollback=old["release"])
    assert live.read_text()=="old" and not (sites/"trial"/site.SPA).exists()
    live.write_text("foreign revision")
    with pytest.raises(ValueError):site.deploy(tmp_path,"trial",s)
    assert live.read_text()=="foreign revision"
    with pytest.raises(ValueError):site.deploy(tmp_path,"../trial",s)

@pytest.mark.skipif(sys.platform!='linux',reason="no local symlink privilege required")
def test_static_link_is_rejected(tmp_path):
    src=tmp_path/"folder";src.mkdir()
    doc=tmp_path/"page.html";doc.write_bytes(b"outside")
    (src/"index.html").symlink_to(doc)
    with pytest.raises(ValueError):site.stage(src,tmp_path/"site",False)
