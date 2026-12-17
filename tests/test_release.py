"""Deploy checks in throw-away directories. Never changes a live systemd unit."""
import hashlib,io,sys,tarfile
from pathlib import Path
import pytest
from deployment import release as r

def test_manifest_integrity_and_source_only(tmp_path):
    archive=tmp_path/'source.tgz'
    def create(name):
        with tarfile.open(archive,'w:gz') as tar:
            info=tarfile.TarInfo(name)
            info.size=5
            tar.addfile(info,io.BytesIO(b"never"))
        return r.file_sha(archive)
    for name in ('../conf','server/.env','web/node_modules/one','deploy/token.key'):
        sha=create(name)
        with pytest.raises(r.BadBuild):r.unpack(archive,tmp_path/'stage',sha)
        assert not (tmp_path/'stage').exists()
    with pytest.raises(r.BadBuild):r.unpack(archive,tmp_path/'stage','0'*64)

@pytest.mark.skipif(sys.platform!='linux',reason='requires Linux directory exchange')
def test_multiple_directories_roll_back_together(tmp_path):
    pairs=[]
    for i in range(3):
        left,right=tmp_path/f'candidate_{i}',tmp_path/f'live_{i}'
        for dir,content in ((left,'new'),(right,'old')):
            dir.mkdir()
            (dir/'v').write_text(content)
        pairs.append((left,right))
    def state():
        return [(left.joinpath('v').read_text(),right.joinpath('v').read_text()) for left,right in pairs]
    def check_new():
        assert state()==[('old','new')]*3
        raise r.BadBuild('deliberately unhealthy')
    with pytest.raises(r.BadBuild):r.exchange(pairs,check_new)
    assert state()==[('new','old')]*3
    assert r.exchange(pairs,state)==[('old','new')]*3
    assert r.exchange(pairs,state)==[('new','old')]*3
