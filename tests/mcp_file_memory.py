"""Optional real MCP SDK stdio test with EDone's disposable accounts and no external provider.

Run with python tests/mcp_file_memory.py after installing mcp >= 1.26, < 2 in a test environment.
"""
import asyncio
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bridge import edone_bridge as bridge, edone_memory as memory, edone_window as windowing
from demo.collaboration import sandbox


def child(work):
    with sandbox() as (C, people):
        from fastapi.testclient import TestClient
        from server import app, auth, access
        owner, actor = people["owner"], people["proposal"]
        book = C.dispatch(owner, "memory.start", dict(title="示例", goal="检查签收日"))
        update = C.dispatch(owner, "memory.record", dict(id=book["id"],head=1,kind="decision",
                            text="按实际签收日期核对图纸。",summary="核对方式"))
        args = dict(id=book["id"],head=update["head"],parts=[2],role="execute",recipient=actor.uid)
        proof = C.dispatch(owner,"memory.preview",args)["proof"]
        grant = C.dispatch(owner,"memory.share",dict(**args,proof=proof,confirmed=True))
        key = dict(id=grant["id"],head=grant["head"],confirmed=True)
        token = access.issue(actor,"offline",["memory.incoming","memory.status","memory.index","memory.section",
                                             "context.pending","context.receipt"],1)

        with TestClient(app.app,base_url="https://"+auth.HOSTS["mcp"]) as http:
            http.headers.update({"Authorization":"Bearer "+token["token"]})

            class Local(bridge.Client):
                stopped = False

                def post(self, msg):
                    if not self.stopped and (work/"stop").exists():
                        C.dispatch(owner, "memory.revoke", key)
                        self.stopped = True
                    result = http.post("/mcp",json=msg)
                    return None if result.status_code == 202 else result.json()

            class Fixture:
                def read(self):
                    return windowing.Budget(64000, 4000)

            client = Local()
            assert client.call("memory.incoming")["items"][0]["id"] == grant["id"]
            reader = memory.Reader(client, grant["id"], "example", Fixture())
            with memory.collab.exclusive(reader.directory):
                memory.stdio(reader)
            assert C.dispatch(owner, "context.removals", {})["counts"] == {"removed":1}
            assert "REMOVE_CONTEXT" in reader.marker.read_text(encoding="utf-8")
            (work/"ack").touch()


async def parent(work):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    event = asyncio.Event()

    async def report(params):
        if "REMOVE_CONTEXT" in str(params.data):
            assert "按实际签收日期" not in str(params.data)
            event.set()

    params = StdioServerParameters(command=sys.executable,
              args=["-I","-B","-X","utf8",str(Path(__file__).resolve()),"--child",str(work)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read,write,logging_callback=report) as session:
            await session.initialize()
            catalog = await session.list_tools()
            assert {t.name for t in catalog.tools} == set(memory.SCHEMA)

            async def tool(name, **args):
                return await session.call_tool("edone.memory_"+name, args)

            assert (await tool("index",receiver="a"*64)).isError
            idx = await tool("index")
            assert not idx.isError and "按实际签收日期" not in idx.content[0].text, idx
            page = json.loads(idx.content[0].text)
            part, = page["items"]
            used = dict(head=page["head"], part=part["part"], sha=part["sha"])
            section = await tool("section", **used)
            assert not section.isError and "按实际签收日期" in section.content[0].text
            (work/"stop").touch()
            # No tool call here. The connected client must see the stop while idle.
            await asyncio.wait_for(event.wait(), 20)
            expired = await tool("section", **used)
            assert expired.isError and "REMOVE_CONTEXT" in expired.content[0].text
    assert (work/"ack").exists()
    print("Real SDK stdio, MCP HTTP, restricted directory, section, idle removal notification, frozen read and receipt: ok")


if __name__ == "__main__":
    if len(sys.argv)==3 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory(prefix="edone-mcp-reader-") as tmp:
            asyncio.run(parent(Path(tmp)))
