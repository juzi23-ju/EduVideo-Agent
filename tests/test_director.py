import asyncio
import json
from types import SimpleNamespace

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import sys

from app.director import drive, ROOT, tool_output
from app.director_tools import server


def setup_job(folder, **overrides):
    job = dict(id="test", topic="圆", demo="circle", aspect="16:9",duration=80)
    job.update(overrides)
    (folder/"status.json").write_text(json.dumps(job))
    (folder/"storyboard.json").write_bytes(
        (ROOT/"examples/auto-circle-equation-v2/storyboard.json").read_bytes())
    return job


def test_real_mcp_and_offline_permissions(tmp_path):
    setup_job(tmp_path)
    async def check():
        params = StdioServerParameters(command=sys.executable,
            args=["-X","utf8","-m","app.director_tools",str(tmp_path)],cwd=str(ROOT))
        async with stdio_client(params) as (r,w):
            async with ClientSession(r,w) as session:
                await session.initialize()
                assert len((await session.list_tools()).tools)==6
                assert (await session.call_tool("finish",{"take":1})).isError
                assert (await session.call_tool("render_video",{})).isError
                assert (await session.call_tool("write_storyboard",{})).isError
                await session.call_tool("plan_lesson",dict(objective="圆心",preset="paper"))
                result=await session.call_tool("inspect_storyboard",{})
                assert tool_output(result)["templates"][1]=="geometry_circle"
    asyncio.run(check())


def test_director_replans_and_selects_first_version(tmp_path, monkeypatch):
    job=setup_job(tmp_path,demo=None)
    mcp=server(tmp_path)
    def fake_run(args,**kwargs):
        if "--out" in args:
            work=tmp_path / ("take-1" if not (tmp_path/"take-2").exists() else "take-2") / "work"
            work.mkdir()
            (work/"report.json").write_text(json.dumps(dict(duration_seconds=60,
                actual_deviation_pct=-25,quality=dict(parts={},visual_failures=[]),
                reused_scenes=[],preset="paper")))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr("app.director_tools.subprocess.run",fake_run)
    class Session:
        async def initialize(self): pass
        async def list_tools(self):
            return SimpleNamespace(tools=await mcp.list_tools())
        async def call_tool(self,name,args,**kw):
            output = await mcp.call_tool(name,args)
            if isinstance(output,tuple):
                return SimpleNamespace(isError=False,structuredContent=output[1])
            return SimpleNamespace(isError=False,structuredContent=None,content=output)
    steps=iter([("plan_lesson",dict(preset="paper",objective="圆心位置")),
                ("write_storyboard",{}),("inspect_storyboard",{}),
                ("render_video",{}),("evaluate_video",{}),
                ("write_storyboard",dict(adjustment="补充一个例题")),
                ("inspect_storyboard",{}),("render_video",{}),
                ("evaluate_video",{}),("finish",dict(take=1))])
    async def choose(messages,tools,ledger):
        name,args=next(steps)
        assert name in [tool["function"]["name"] for tool in tools]
        if "adjustment" in args:
            assert json.loads(messages[-1]["content"])["deviation_pct"]==-25
        return dict(id=str(len(messages)),type="function",
                    function=dict(name=name,arguments=json.dumps(args))),0
    assert asyncio.run(drive(Session(),job,tmp_path,choose))["selected"]==1
    trace=json.loads((tmp_path/"director.json").read_text(encoding="utf8"))
    assert len(trace["steps"])==10


def test_unknown_mode(tmp_path):
    from app.main import create_app
    from fastapi.testclient import TestClient
    c=TestClient(create_app(tmp_path))
    assert c.post("/api/jobs",json={"topic":"x","director":"false"}).status_code==422
