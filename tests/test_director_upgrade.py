import asyncio
import json
from types import SimpleNamespace

import pytest
from app.director import drive
from app.director_tools import server
from app.skills import Skills
from app.vision_review import scene_frame_plan
from app.quality import repair_targets
from app.main import create_app
from fastapi.testclient import TestClient


def test_multi_frame():
    timing=dict(scene_id="a",start=5,duration=6,multi_frame=True,
                steps=[dict(say=t,duration=2) for t in "甲乙丙"])
    plan=scene_frame_plan([timing])
    assert [p["say"] for p in plan]==list("甲乙丙")
    assert [p["frame_at"] for p in plan]==[5.5,8,10.85]
    assert len(scene_frame_plan([dict(timing,duration=.4)]))==1
    frames=[dict(scene_id="a",issues=[dict(type=t)],**{"pass":False})
            for t in ("subtitle_occlusion","overflow")]
    assert not repair_targets(dict(frames=frames))


def test_semantic_gates():
    class Stub:
        def embed_texts(self,texts):
            return [[1,0]]*len(texts)
    job=dict(topic="小球轨迹",skill_modes={"formula-animation":"off"})
    scores=Skills(job).semantic_route(job,Stub())
    assert set(scores)=={"math-teaching","coordinate-plotting"}
    assert Skills(dict(job,subject="历史")).semantic_route(job,None)=={}
    assert Skills(job).semantic_route(dict(job,demo="circle"),None)=={}
    job.update(semantic_skills=list(scores))
    assert Skills(job).selected["coordinate-plotting"]=="语义"


def test_semantic_queue(tmp_path,monkeypatch):
    seen=[]
    def runner(job,folder):
        seen.append(job)
        return {"draft":True}
    monkeypatch.setattr("app.materials.BailianEmbeddingProvider.embed_texts",
                        lambda self,texts:[[1,0]]*len(texts))
    with TestClient(create_app(tmp_path,pipeline_runner=runner)) as c:
        payload=dict(topic="小球轨迹",director=True,draft=True,skill_semantic=True)
        assert c.post("/api/jobs",json=payload).status_code==202
    assert len(seen[0]["semantic_skills"])==2


@pytest.mark.parametrize("fail",["inspect_storyboard","render_video","plan_lesson"])
def test_director_recovery(tmp_path,fail):
    history=[]
    class Session:
        async def initialize(self): pass
        async def list_tools(self):
            names=["plan_lesson","write_storyboard","inspect_storyboard","render_video","evaluate_video","finish"]
            return SimpleNamespace(tools=[SimpleNamespace(name=k,description=k,
                inputSchema={"type":"object","properties":{"take":{"type":"integer"}}}) for k in names])
        async def call_tool(self,name,args,**kwargs):
            history.append(name)
            error=name==fail and history.count(name)==(2 if fail=="render_video" else 1)
            return SimpleNamespace(isError=error,structuredContent={"take":1,"selected":args.get("take")})
    async def choose(messages,tools,ledger):
        opts=[t["function"]["name"] for t in tools]
        if "render_video" in opts:
            name="render_video"
        elif "finish" in opts and fail=="render_video":
            name="write_storyboard"
        elif "finish" in opts:
            name="finish"
        else:
            name=opts[0]
        assert name in opts
        args={"take":1} if name=="finish" else {}
        return dict(id=str(len(history)),type="function",
                    function=dict(name=name,arguments=json.dumps(args))),0
    assert asyncio.run(drive(Session(),dict(topic="圆"),tmp_path,choose))["selected"]==1
    trace=json.loads((tmp_path/"director.json").read_text(encoding="utf8"))
    assert len(history)<=10
    assert any(s.get("recovery") for s in trace["steps"])
    assert history.count("evaluate_video")==1
    assert history[-1]=="finish"


def test_outline_reaches_writer(tmp_path,monkeypatch):
    (tmp_path/"status.json").write_text(json.dumps(dict(topic="圆",duration=80)))
    commands=[]
    def stub(cmd,**kwargs):
        commands.append(cmd)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr("app.director_tools.subprocess.run",stub)
    mcp=server(tmp_path)
    async def invoke():
        await mcp.call_tool("plan_lesson",dict(preset="paper",objective="作图",outline=["设定半径","验证距离"]))
        await mcp.call_tool("write_storyboard",{})
    asyncio.run(invoke())
    assert "设定半径 → 验证距离" in str(commands[0])


def test_saved_preset_offline():
    from app.director import local_choice
    job=dict(demo="circle",topic="圆",aspect="16:9",preferred_preset="paper")
    assert local_choice(job,[])[1]["preset"]=="paper"
