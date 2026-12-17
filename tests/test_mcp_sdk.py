"""Exercise an external MCP client against isolated ASGI, never the production host."""
import asyncio,base64,hashlib,io,zipfile
from contextlib import asynccontextmanager
import httpx,pytest
from conftest import C
from server.app import access,app

def test_official_streamable_http(users):
    mcp=pytest.importorskip("mcp")
    from mcp.client.streamable_http import streamable_http_client
    admin,alice,bob=users
    sender=access.issue(alice,"备课电脑",['minutes.publish','minutes.withdraw','skill.upload','skill.withdraw'],1)
    allowed=['minutes.list','minutes.read','session.list','session.get','session.register','context.attach','context.inbox','context.pull','context.ack',
             'skill.list','skill.manifest','skill.read','skill.download']
    recipient=access.issue(bob,"第二位老师",allowed,1)
    @asynccontextmanager
    async def client(t,full=False):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),headers={'Authorization':'Bearer '+t['token']}) as http:
            async with streamable_http_client("https://mcp.team.example.test/mcp"+("/full" if full else ""),http_client=http) as (read,write,_):
                async with mcp.ClientSession(read,write) as session:
                    info=await session.initialize()
                    assert info.serverInfo.name=='edone'
                    yield session
    async def invoke(session,method,**args):
        result=await session.call_tool(method,args)
        assert not result.isError,str(result.content)[:150]
        return result.structuredContent
    async def run():
        async with client(sender,True) as teacher,client(recipient,True) as guest:
            catalog=await guest.list_tools()
            assert set(allowed)=={x.name for x in catalog.tools}
            assert (await guest.call_tool("minutes.publish",{})).isError
            args=dict(agent="MCP SDK",device="演示机",source="testmeeting123",title="会议测试",summary="讲师确认范围",transcript="我来准备第一轮练习")
            assert (await teacher.call_tool("minutes.publish",dict(args,confirm_team=False))).isError
            record=await invoke(teacher,"minutes.publish",**args,confirm_team=True)
            sid=record["id"]
            assert (await invoke(guest,"minutes.list"))["items"][0]["id"]==sid
            assert (await invoke(guest,"session.list",scope="team"))["items"][0]["id"]==sid
            assert args["transcript"] in (await invoke(guest,"minutes.read",id=sid,part="transcript"))["body"]
            target=(await invoke(guest,"session.register",mode="handoff",title="方案",body="从公开听记导入",agent="MCP SDK",device="教室"))["id"]
            edge=(await invoke(guest,"context.attach",source=sid,target=target,version=1))["id"]
            got=await invoke(guest,"context.pull",id=edge,window=dict(window_tokens=1000000,used_tokens=200))
            assert got["sha"]==hashlib.sha256(got["body"].encode()).hexdigest()
            await invoke(guest,"context.ack",id=edge,sha=got["sha"])
            await invoke(teacher,"minutes.withdraw",id=sid,version=1)
            assert not (await invoke(guest,"minutes.list"))["items"]
            assert not (await invoke(guest,"context.inbox",target=target))["active"]
            assert (await guest.call_tool("context.pull",{"id":edge})).isError
            body="---\nname: class-guide\ndescription: 示例课程练习\n---\n请让学员说明来源。\n"
            skill=await invoke(teacher,"skill.upload",agent="MCP SDK",device="演示机",filename="SKILL.md",confirm_team=True,content=body)
            uri=(await guest.list_resources()).resources[0].uri
            assert (await guest.read_resource(uri)).contents[0].text==body
            download=await invoke(guest,"skill.download",id=skill["id"],inline=True)
            raw=base64.b64decode(download["base64"],validate=True)
            assert hashlib.sha256(raw).hexdigest()==download["sha256"]
            with zipfile.ZipFile(io.BytesIO(raw)) as package:assert package.read("SKILL.md")==body.encode()
            await invoke(teacher,"skill.withdraw",id=skill["id"])
            assert not (await guest.list_resources()).resources
        async with client(sender) as teacher,client(recipient) as guest:
            assert {x.name for x in (await guest.list_tools()).tools}=={"edone.read","edone.write","edone.catalog","edone.describe"}
            assert {x.name for x in (await teacher.list_tools()).tools}=={"edone.write","edone.catalog","edone.describe"}
            tools=await invoke(guest,"edone.catalog",group="minutes")
            assert {t["name"] for t in tools["items"]}=={"minutes.list","minutes.read"} and "inputSchema" not in str(tools)
            assert (await guest.call_tool("edone.describe",{"name":"minutes.publish"})).isError
            async def selected(session,tool_name,params):
                desc=await invoke(session,"edone.describe",name=tool_name)
                assert desc["name"]==tool_name and desc["inputSchema"]["type"]=="object"
                return await invoke(session,desc["invoke"],name=tool_name,arguments=params,schema_id=desc["schema_id"])
            signed=await selected(teacher,'minutes.publish',dict(args,confirm_team=True,source="new_mcp_meeting"))
            assert (await selected(guest,"minutes.list",{}))["items"][0]["id"]==signed["id"]
            assert (await selected(guest,"session.list",dict(scope="team")))["items"][0]["id"]==signed["id"]
            await selected(teacher,"minutes.withdraw",dict(id=signed['id'],version=signed['version']))
            assert not (await selected(guest,"minutes.list",{}))['items']
    asyncio.run(asyncio.wait_for(run(),timeout=25))
