"""Run one application-owned workflow interpreter and reconcile private search data."""
from .core import *
from . import loops,projects,minutes,abilities,knowledge,courses,auth
import subprocess,signal,threading
running=True
stopping=threading.Event()
def stop(*args):
    global running
    running=False;stopping.set()
def marker(db,name):
    return scalar(db,"SELECT val FROM markers WHERE name=?",(name,))
def mark(db,name,value):
    db.execute("INSERT OR REPLACE INTO markers VALUES(?,?)",(name,value))
def refresh(db):
    minutes.refresh_index(db)
    # Take the generation and queue length together. Publications can arrive
    # during indexing. Only acknowledge the generation whose files were ready.
    with transaction(db):
        current=marker(db,"minute-generation") or "0"
        stamp=marker(db,"minute-indexed")
        if scalar(db,"SELECT 1 FROM index_queue LIMIT 1"):return False
    if current!=stamp:
        idx=KNOWLEDGE/'index'
        command=[str(BIN/'sag'),'add',str(idx),'--types','md','--timeout','180','--json']
        subprocess.run(command,capture_output=True,env=dict(HOME=str(ROOT/'home'),PATH='/usr/bin:/bin',SAG_DATA_DIR=str(ROOT/'sagdata'),LANG="C.UTF-8"),
                         timeout=195,check=True)
        mark(db,"minute-indexed",current)
    return True

def index_loop():
    with connection() as db:
        while running:
            try:
                if (not marker(db,"minute-indexed") or marker(db,"minute-indexed")!=(marker(db,"minute-generation") or "0")
                        or scalar(db,"SELECT 1 FROM index_queue LIMIT 1")):
                    if not refresh(db):
                        stopping.wait(0.5);continue
                    mark(db,"index-health",dump({"time":now(),"ok":True}))
                stopping.wait(2)
            except Exception as e:
                log.warning("index refresh failed: %s",type(e).__name__)
                mark(db,"index-health",dump({"time":now(),"ok":False}))
                stopping.wait(20)
def main():
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    init();count=0;index_thread=None
    with connection() as db:
        while running:
            try:
                if index_thread is None or not index_thread.is_alive():
                    index_thread=threading.Thread(target=index_loop,name='sag-index',daemon=True)
                    index_thread.start()
                if count%120==0:
                    auth.clear_expired(db)
                    knowledge.live.expire_pending(db)
                    for user in rows(db,"""SELECT * FROM users WHERE verified<? AND active=1 AND id IN
                            (SELECT owner FROM workflows WHERE enabled=1 OR id IN (SELECT workflow FROM runs WHERE status='queued'))""",
                            (now()-auth.MEMBERSHIP_TTL,)):
                        try:auth.renew_membership(db,user)
                        except Problem:
                            db.execute('UPDATE workflows SET enabled=0 WHERE owner=?',(user['id'],))
                            db.execute("UPDATE runs SET status='stopped' WHERE owner=? AND status='queued'",(user['id'],))
                loops.tick(db)
                if count%5==0:
                    db.execute("INSERT OR REPLACE INTO markers VALUES('worker',?)",(dump({"ok":True,"time":now()}),))
            except Exception as e:
                log.warning('worker step failed: %s',type(e).__name__)
                db.execute("INSERT OR REPLACE INTO markers VALUES('worker',?)",(dump({"ok":False,"time":now()}),))
            stopping.wait(2)
            count+=1
if __name__=="__main__":main()
