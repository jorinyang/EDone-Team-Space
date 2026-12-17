"""Recovery operations only touch temporary, synthetic tenant data."""
import json, os, sqlite3
from conftest import C,call,pytest
from server import access
from deployment import snapshot as snap

def fixture(root,reader):
    for k in ('courses','public','evidence','office','knowledge/index/听记','sagdata','config','vault','blobs'):
        (root/k).mkdir(parents=True,exist_ok=True)
    for database in snap.DBS[1:]:
        con=sqlite3.connect(root/database)
        con.execute('CREATE TABLE checkup(k PRIMARY KEY)')
        con.close()
    raw=b'demo file'
    h=C.digest(raw)
    original=root/'blobs'/h[:2]/h
    original.parent.mkdir()
    original.write_bytes(raw)
    (root/'evidence/catalog.json').write_text(json.dumps([dict(sha=h,size=len(raw))]))
    (root/'ingestion.json').write_text('{}')
    for name in ('ding.env','bridge.env'):(root/'config'/name).write_text('example')
    r=call(reader,'session.register',title='交接',body="一个版本")
    call(reader,'session.update',title='交接',body="第二个版本",version=1,id=r['id'])
    call(reader,'memory.save',title='上次卡点',body='缺少材料')
    call(reader,'minutes.publish',title='进度复盘',source='test-meeting',confirm_team=True,summary='公开版')
    access.issue(reader,"这台设备",["session.get"],1)
    reader.db.execute("INSERT INTO logins VALUES('example',?,'host','family','csrf',1)",(reader.uid,))
    reader.db.execute("INSERT INTO workflows (id,name,enabled) VALUES ('flow','临时',1)")
    return original

def test_recovery_set_and_tamper_detection(tmp_path,users,monkeypatch):
    from types import SimpleNamespace
    owner=users[0]
    original=fixture(tmp_path,owner)
    vault=tmp_path/'vault'
    # /tmp is often a small tmpfs. Exercise both branches deterministically.
    monkeypatch.setattr(snap.shutil,"disk_usage",lambda _:SimpleNamespace(free=20))
    with pytest.raises(snap.Invalid,match='insufficient space'):
        snap.create(tmp_path,vault,tmp_path/'config',True)
    monkeypatch.setattr(snap.shutil,"disk_usage",lambda _:SimpleNamespace(free=12<<30))
    st=snap.create(tmp_path,vault,tmp_path/'config',True)
    sid=st['id']
    assert st['originals']==1 and (vault/sid).is_dir()
    saved=vault/'originals'/original.parent.name/original.name
    assert saved.read_bytes()==original.read_bytes() and not saved.samefile(original)
    assert snap.rehearse(vault,sid)['drill']=='ok'
    out=snap.rehearse(vault,sid,True)
    copy=vault/out['prepared']
    with snap.contextlib.closing(sqlite3.connect(copy/snap.DBS[0])) as db:
        assert not db.execute('SELECT 1 FROM logins').fetchall()
        assert not db.execute('SELECT 1 FROM tokens WHERE revoked IS NULL').fetchall()
        assert not db.execute('SELECT 1 FROM workflows WHERE enabled=1').fetchall()
        assert db.execute('SELECT count(*) FROM index_queue').fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM revisions').fetchone()[0]==3
    for table,where in (('tokens','revoked IS NULL'),('logins','1'),('workflows','enabled=1')):
        assert C.scalar(owner.db,'SELECT count(*) FROM '+table+' WHERE '+where)==1
    saved.write_bytes(b'bad bytes')
    with pytest.raises(snap.Invalid,match='backup originals'):snap.validate(vault,sid)
    assert original.read_bytes()==b'demo file'
    saved.write_bytes(original.read_bytes())
    (vault/sid/'ingestion.json').write_bytes(b'invalid')
    with pytest.raises(snap.Invalid,match='snapshot checksum'):snap.validate(vault,sid)
    with pytest.raises(snap.Invalid):snap.validate(vault,'../'+sid)

@pytest.mark.skipif(os.name!='posix',reason='ECS filesystem rules')
def test_fails_closed_on_symlink(users,tmp_path):
    original=fixture(tmp_path,users[1])
    (tmp_path/'courses/redirect').symlink_to(original)
    with pytest.raises(snap.Invalid,match='symlink'):
        snap.create(tmp_path,tmp_path/'vault',tmp_path/'config')
    assert not list((tmp_path/'vault').iterdir())
