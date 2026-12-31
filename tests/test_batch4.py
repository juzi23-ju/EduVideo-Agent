"""Batch4 tests: materials, new manim templates, web UI (all mock)."""
import json
import math
import time

import pytest
from fastapi.testclient import TestClient

from app.budget import BudgetExceeded
from app.main import create_app
from app.materials import (BailianEmbeddingProvider, FakeEmbeddingProvider,
                           MaterialError, MaterialLibrary, cosine,
                           infer_kind)
from app.render_manim import TEMPLATE_SCENES
from app.storyboard import (MANIM_TEMPLATES, StoryboardError,
                            evaluate_function, parse_storyboard,
                            resolved_params, triangle_geometry)


def _scene(template, params=None):
    scene = {"scene_id": "s1", "route": "manim", "template": template,
             "title": "t", "steps": [{"say": "讲"}]}
    if params is not None:
        scene["params"] = params
    return parse_storyboard({"title": "t", "scenes": [scene]}).scenes[0]


# ---- materials -------------------------------------------------------

def test_fake_embedding_deterministic_and_ranking(tmp_path):
    lib = MaterialLibrary(tmp_path / "m.db", FakeEmbeddingProvider())
    lib.add("a.png", "抛物线开口向上的二次函数图像", tags=["数学"])
    lib.add("b.mp4", "匀变速直线运动的实验视频", tags=["物理"])
    lib.add("c.png", "二次函数顶点坐标示意图", tags=["数学"])
    results = lib.search("二次函数图像", top_k=2)
    assert results[0]["path"] in ("a.png", "c.png")
    assert results[0]["score"] >= results[1]["score"]
    assert lib.list(kind="video")[0]["path"] == "b.mp4"
    # upsert same path updates instead of duplicating
    lib.add("a.png", "更新后的描述")
    assert len(lib.list()) == 3
    lib.close()


def test_material_validation_and_kind_inference(tmp_path):
    assert infer_kind("x.JPG") == "image"
    assert infer_kind("x.mp4") == "video"
    assert infer_kind("x.unknownext") == "other"
    lib = MaterialLibrary(tmp_path / "m.db", FakeEmbeddingProvider())
    with pytest.raises(MaterialError):
        lib.add("a.png", "  ")
    with pytest.raises(MaterialError):
        lib.search("")
    lib.close()


def test_bailian_embedding_budget_cache_and_ledger(tmp_path):
    calls = []

    def fake_embed(texts):
        calls.append(list(texts))
        return [[1.0, 0.0]] * len(texts), {"total_tokens": 10}

    provider = BailianEmbeddingProvider(
        tmp_path / "cache", budget_cny=1.0,
        ledger_path=tmp_path / "usage.json", embed_fn=fake_embed)
    assert provider.embed_texts(["抛物线"]) == [[1.0, 0.0]]
    assert provider.embed_texts(["抛物线"]) == [[1.0, 0.0]]  # cache hit
    assert len(calls) == 1
    ledger = json.loads((tmp_path / "usage.json").read_text("utf-8"))
    assert ledger["entries"][0]["kind"] == "embedding"
    assert ledger["total_estimated_cny"] > 0


def test_bailian_embedding_budget_gate_refuses(tmp_path):
    def fake_embed(texts):  # pragma: no cover - must not be called
        raise AssertionError("API must not be called over budget")

    provider = BailianEmbeddingProvider(
        tmp_path / "cache", budget_cny=0.0000001,
        ledger_path=tmp_path / "usage.json", embed_fn=fake_embed)
    with pytest.raises(BudgetExceeded):
        provider.embed_texts(["一段足够长的描述文本用于触发预算闸"])


def test_cosine_basics():
    assert cosine([1, 0], [1, 0]) == 1.0
    assert cosine([1, 0], [0, 1]) == 0.0
    assert cosine([], []) == 0.0


# ---- manim templates -------------------------------------------------

def test_registry_consistency():
    assert set(TEMPLATE_SCENES) == MANIM_TEMPLATES
    assert TEMPLATE_SCENES["function_graph"] == "FunctionGraphScene"
    assert TEMPLATE_SCENES["geometry_triangle"] == "GeometryTriangleScene"


def test_function_graph_defaults_and_eval():
    scene = _scene("function_graph")
    params = resolved_params(scene)
    assert params["func_type"] == "sin"
    assert evaluate_function(params, math.pi / 2) == pytest.approx(1.0)
    scene = _scene("function_graph",
                   {"func_type": "poly", "coeffs": [1, -2, 1]})
    assert evaluate_function(resolved_params(scene), 3) == pytest.approx(4.0)
    scene = _scene("function_graph", {"func_type": "log"})
    assert math.isnan(evaluate_function(resolved_params(scene), -1))
    scene = _scene("function_graph", {"func_type": "tan"})
    assert math.isnan(evaluate_function(resolved_params(scene), math.pi / 2))


def test_function_graph_param_validation():
    for bad in ({"func_type": "eval"}, {"func_type": "__import__"},
                {"amplitude": 0}, {"x_min": 5, "x_max": 5},
                {"coeffs": []}, {"coeffs": [1] * 6},
                {"coeffs": ["x"]}, {"unknown": 1}):
        with pytest.raises(StoryboardError):
            _scene("function_graph", bad)


def test_geometry_triangle_defaults_and_validation():
    scene = _scene("geometry_triangle")
    geo = triangle_geometry(resolved_params(scene))
    assert geo["sides"]["AB"] == pytest.approx(4.0)
    assert geo["sides"]["BC"] == pytest.approx(5.0)
    assert geo["angles"]["A"] == pytest.approx(90.0)
    assert sum(geo["angles"].values()) == pytest.approx(180.0)
    with pytest.raises(StoryboardError):  # collinear
        _scene("geometry_triangle",
               {"ax": 0, "ay": 0, "bx": 1, "by": 1, "cx": 2, "cy": 2})


# ---- web UI ----------------------------------------------------------

def _client(tmp_path, runner=None):
    output = tmp_path / "output"
    output.mkdir()
    (output / "demo-x.mp4").write_bytes(b"fake-mp4")
    ledger = output / "tts-usage.json"
    ledger.write_text(json.dumps(
        {"budget_cny": 1.0, "total_estimated_cny": 0.19,
         "entries": [{"kind": "tts", "estimated_cny": 0.19}]}),
        encoding="utf-8")
    app = create_app(output_dir=output, ledger_path=ledger,
                     pipeline_runner=runner or (lambda job, out: {"ok": 1}))
    return TestClient(app)


def test_web_health_page_videos_usage(tmp_path):
    client = _client(tmp_path)
    assert client.get("/health").json()["status"] == "ok"
    page = client.get("/")
    assert page.status_code == 200 and "知识点" in page.text
    videos = client.get("/api/videos").json()
    assert videos[0]["name"] == "demo-x.mp4"
    assert client.get("/videos/demo-x.mp4").status_code == 200
    usage = client.get("/api/usage").json()
    assert usage["total_estimated_cny"] == 0.19


def test_web_path_traversal_blocked(tmp_path):
    client = _client(tmp_path)
    assert client.get("/videos/..%2Ftts-usage.json").status_code == 404
    assert client.get("/videos/nope.mp4").status_code == 404
    assert client.get("/videos/demo-x.txt").status_code == 404


def test_web_job_flow_mock_runner(tmp_path):
    seen = []

    def runner(job, output_dir):
        seen.append(job["topic"])
        return {"ok": True}

    client = _client(tmp_path, runner=runner)
    resp = client.post("/api/jobs", json={
        "topic": "勾股定理", "subject": "数学",
        "duration": 80, "aspect": "9:16"})
    assert resp.status_code == 202
    job_id = resp.json()["id"]
    for _ in range(50):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert job["status"] == "done"
    assert seen == ["勾股定理"]
    assert client.get("/api/jobs").json()[0]["id"] == job_id


def test_web_job_validation_and_failure(tmp_path):
    def runner(job, output_dir):
        raise RuntimeError("boom")

    client = _client(tmp_path, runner=runner)
    assert client.post("/api/jobs", json={"topic": ""}).status_code == 422
    assert client.post("/api/jobs", json={
        "topic": "x", "aspect": "4:3"}).status_code == 422
    assert client.post("/api/jobs", json={
        "topic": "x", "duration": 5}).status_code == 422
    job_id = client.post("/api/jobs", json={"topic": "x"}).json()["id"]
    for _ in range(50):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] == "failed":
            break
        time.sleep(0.05)
    assert job["status"] == "failed" and "boom" in job["error"]
    assert client.get("/api/jobs/missing").status_code == 404
