import asyncio
import json
import pytest
from fastapi.testclient import TestClient
from app.skills import Skills
from app.main import create_app
from app.director_tools import server


def test_route_and_permissions():
    s = Skills(dict(topic="圆的方程", skill_modes={"formula-animation":"off"}))
    assert not s.loaded
    assert s.selected["coordinate-plotting"] == "规则"
    assert s.for_tool("evaluate_video") == ["video-review"]
    assert "geometry_circle" in s.context("write_storyboard")
    assert "video-review" not in s.loaded
    with pytest.raises(ValueError):
        s.add(["formula-animation"])


def test_draft_and_manual():
    s = Skills(dict(topic="历史", draft=True, skill_modes={"math-teaching":"on"}))
    assert not s.for_tool("evaluate_video")
    assert s.selected["math-teaching"] == "手动"
    s.add(["formula-animation"])
    assert s.selected["formula-animation"] == "模型"


def test_catalog(tmp_path):
    c = TestClient(create_app(tmp_path))
    assert len(c.get("/api/skills").json()) == 5
    for key in ("../x","video-review"):
        assert c.post("/api/jobs",json={"topic":"圆","director":True,
                                        "skill_modes":{key:"off"}}).status_code == 422


def test_model_selection_reaches_writer(tmp_path, monkeypatch):
    job = dict(topic="示例",duration=80)
    (tmp_path/"status.json").write_text(json.dumps(job))
    calls = []
    def fake(args, **kwargs):
        calls.append(args)
        return type("Done", (), {"returncode":0})()
    monkeypatch.setattr("app.director_tools.subprocess.run", fake)
    mcp = server(tmp_path)
    async def exercise():
        await mcp.call_tool("plan_lesson", dict(preset="paper", objective="绘图",
                                               extra_skills=["coordinate-plotting"]))
        await mcp.call_tool("write_storyboard", {})
    asyncio.run(exercise())
    assert "geometry_circle" in str(calls)
    assert "video-review" not in str(calls)
