"""Integration check on an ECS. Temporary SQLite state, real loopback-only SAG.

Only the two synthetic, random, unresolvable index entries touch the live index.
No user, token, meeting, audit entry or board item is created in live state.
"""
import argparse,secrets,sys,tempfile,subprocess,time,json
from pathlib import Path

def check(directory):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from server import core as C,knowledge as kb,minutes,handoffs,worker
    live=C.STATE.resolve()
    state=directory/"state"
    assert not state.exists() and state.resolve()!=live and state.is_absolute()
    for module in (C,minutes,handoffs,worker,kb):module.STATE=state
    C.init()
    with C.connection() as db:
        real=Path(db.execute('PRAGMA database_list').fetchone()['file']).resolve()
        if real.parent!=state.resolve():raise RuntimeError('not an isolated verification database')
        def actor(which):
            u=dict(id=C.key("verify_"),name="隔离验收"+which,ding=C.key('verify_'),created=C.now(),seen=C.now(),verified=C.now(),active=1,role="member")
            C.insert(db,"users",u)
            return C.Context(db,u)
        a,b=actor('甲'),actor('乙')
        sid=None
        once='yd'+secrets.token_hex(8);twice='yd'+secrets.token_hex(8)
        def hit(q,version):
            name=f"{sid}-v{version}.md"
            for attempt in range(6):
                results=kb.sag(q,"fast","听记",12)
                if any(Path(x['absolute_path']).name==name and q in x['content'] for x in results):return True
                if attempt<5:time.sleep(.35)
            return False
        def refresh():
            if not worker.refresh(db):raise RuntimeError("index did not finish")
        options=dict(title='合成资料校验',source=C.key('verify_'),summary='不对应团队资料',confirm_team=True)
        try:
            out=C.dispatch(a,'minutes.publish',dict(options,transcript="临时校验 "+once))
            sid=out['id']
            from sqlite3 import connect
            with connect((live/"edone.sqlite").as_uri()+'?mode=ro',uri=True) as reader:
                if reader.execute("SELECT id FROM sessions WHERE id=?",(sid,)).fetchone():raise RuntimeError("unexpected identifier")
            reader.close()
            refresh()
            assert hit(once,1)
            assert kb.search(b,once,"fast","听记",10)['items'][0]['id']==sid
            assert C.dispatch(b,"session.get",{"id":sid})["sha"]==out["handoff_sha256"]
            print("publish: indexed, active in both views, SHA-256 matches")
            C.dispatch(a,'minutes.publish',dict(options,transcript="新版本 "+twice,version=1))
            refresh()
            assert hit(twice,2) and not hit(once,1)
            print("update: new version indexed, previous version absent")
            C.dispatch(a,"minutes.withdraw",dict(id=sid,version=2))
            assert not kb.search(b,twice,"fast","听记",10)['items']
            assert not C.dispatch(b,'session.list',dict(scope='team'))['items']
            refresh()
            assert not hit(twice,2)
            print("withdraw: both views closed before reindex, file and hit removed after")
        finally:
            if sid:
                m=C.one(db,"SELECT version FROM minutes WHERE id=? AND active=1",(sid,))
                if m:C.dispatch(a,'minutes.withdraw',dict(id=sid,version=m['version']))
                refresh()
                assert not list((kb.KNOWLEDGE/'index'/'听记').glob(sid+'-v*.md'))
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-index",action='store_true',required=True)
    parser.parse_args()
    if not __debug__:raise SystemExit("run without Python -O")
    with tempfile.TemporaryDirectory(prefix="edone-check-") as temp:check(Path(temp))
