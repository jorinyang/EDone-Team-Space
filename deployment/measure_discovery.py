"""Report compact UTF-8 payload sizes for synthetic roles. No real credential or data access."""
from pathlib import Path
import sys, sqlite3, json, contextlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import core as c
from server.app import app,protocol

def size(message):
    return len(c.dump(message).encode("utf8"))

def measure(role):
    with contextlib.closing(sqlite3.connect(":memory:",isolation_level=None)) as db:
        db.row_factory=sqlite3.Row
        db.executescript((c.BASE/"schema.sql").read_text(encoding="utf8"))
        user=dict(id="bench",name="临时验收",role=role,active=1,created=0,seen=0,verified=0,ding="isolated")
        c.insert(db,"users",user)
        visitor=c.Context(db,user,"mcp")
        def request(method,full=False,**params):
            msg=dict(id=1,jsonrpc="2.0",method=method,params=params)
            out=protocol.handle(visitor,msg,full=full)
            if 'result' not in out or out['result'].get('isError'):raise ValueError("invalid result")
            return out
        full=request("tools/list",True)
        minimal=request("tools/list")
        listed=request("tools/call",name="edone.catalog",arguments={"group":"minutes"})
        detail=request("tools/call",name="edone.describe",arguments={"name":"minutes.publish"})
        if "inputSchema" in str(listed):raise ValueError('unexpected schema')
        return dict(role=role,tools=len(full["result"]["tools"]),initial=len(minimal["result"]["tools"]),
                    native_bytes=size(full),progressive_bytes=size(minimal),
                    saved_percent=round(100-size(minimal)*100/size(full),1),
                    meeting_entries=listed["result"]["structuredContent"]["total"],meeting_list_bytes=size(listed),
                    publish_detail_bytes=size(detail),
                    total_until_selected=size(minimal)+size(listed)+size(detail))

if __name__=="__main__":
    for role in c.ROLES:print(json.dumps(measure(role),ensure_ascii=False))
