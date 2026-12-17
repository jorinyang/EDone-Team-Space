from conftest import *
from server import worker

def test_index_generation_retries_and_catches_publication_during_refresh(users,monkeypatch):
    _,u,_=users
    db=u.db
    index=C.KNOWLEDGE/'index'/'听记'
    def publish(n):
        return call(u,'minutes.publish',source=f"interview{n}",title="本周记录",summary="内容"+str(n),confirm_team=True)
    x=publish(1)
    calls=[]
    def update(*args,**kwargs):
        calls.append(len(list(index.glob("*.md"))))
        if len(calls)==1:raise OSError("simulated failure")
        if len(calls)==2:publish(2)
    monkeypatch.setattr(worker.subprocess,"run",update)
    with pytest.raises(OSError):worker.refresh(db)
    assert not worker.marker(db,'minute-indexed')
    worker.refresh(db)
    assert worker.marker(db,'minute-indexed')=='1' and worker.marker(db,'minute-generation')=='2'
    worker.refresh(db)
    assert worker.marker(db,'minute-indexed')=='2'
    call(u,"minutes.withdraw",id=x["id"],version=1)
    worker.refresh(db);worker.refresh(db)
    assert calls==[1,1,2,1]
    assert not list(index.glob(x["id"]+"*.md"))

def test_multi_batch_never_marks_files_ready_too_early(users,monkeypatch):
    _,u,_=users
    def update(*args,**kwargs):
        assert len(list((C.KNOWLEDGE/'index'/'听记').glob("*.md")))==81
    monkeypatch.setattr(worker.subprocess,"run",update)
    for n in range(81):
        call(u,'minutes.publish',source=f"batch-minute-{n}",title="周记",transcript="测试",confirm_team=True)
    assert not worker.refresh(u.db)
    assert not worker.marker(u.db,'minute-indexed')
    assert worker.refresh(u.db)
    assert worker.marker(u.db,'minute-indexed')=='81'
