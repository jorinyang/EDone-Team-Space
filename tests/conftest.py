import os,sys,tempfile,shutil,sqlite3
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
_TEST=tempfile.TemporaryDirectory(prefix="edone-test-")
os.environ["EDONE_ROOT"]=_TEST.name
os.environ["EDONE_DOMAIN"]="team.example.test"
os.environ["DING_ADMIN"]="ding-bootstrap"
os.environ["DING_KEY"]="test-local-app"
os.environ["DING_SECRET"]="test-local-secret"
os.environ["DING_CORP"]="ding-local-test"
from server import core as C
from server import knowledge,projects,handoffs,minutes,topics,materials,loops

@pytest.fixture(autouse=True)
def isolated_request_limits(monkeypatch):
    # Each test has its own application state, including the in-memory rate windows.
    from server import auth
    monkeypatch.setattr(auth, "rate", auth.Limiter())

@pytest.fixture
def users(tmp_path,monkeypatch):
    # Isolate application state per test, even on a host with a live production database.
    for m in list(sys.modules.values()):
        if getattr(m,'__name__','').startswith("server"):
            for k,v in [('ROOT',tmp_path),('STATE',tmp_path/'state'),('KNOWLEDGE',tmp_path/'knowledge'),('EVIDENCE',tmp_path/'evidence'),('BIN',tmp_path/'bin')]:
                if hasattr(m,k):monkeypatch.setattr(m,k,v)
    C.init()
    with C.connection() as db:
        ctx=[]
        for i,role in enumerate(('admin','member','editor')):
            u=dict(id=f'u_{i}',name=['管理员','研究员','负责人'][i],ding=f'd{i}',created=C.now(),
                   seen=C.now(),verified=C.now(),active=1,role=role)
            C.insert(db,"users",u)
            ctx.append(C.Context(db,u))
        yield ctx

def call(c,tool_name,**args):return C.dispatch(c,tool_name,args)
