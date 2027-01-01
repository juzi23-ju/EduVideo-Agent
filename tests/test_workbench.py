import json
import time
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.budget import BudgetLedger
from app.math_checks import check_board
from app.storyboard import parse_storyboard, StoryboardError


def example():
    return {"title": "测试", "scenes": [
        {"scene_id": "s1", "title": "计算", "route": "html", "template": "formula_steps",
         "steps": [{"say": "一加一等于二", "latex": "1+1=2"}]}]}


@pytest.mark.parametrize("template,formula,invalid", [
    ("geometry_circle", "x^2+y^2=9", "x^2+y^2=4"),
    ("parabola", "V=(1,-4)", "V=(0,0)"),
    ("formula_steps", "0.1+0.2=0.3", "1/0=0")])
def test_rules(template, formula, invalid):
    raw = example()
    scene = raw["scenes"][0]
    if template != "formula_steps":
        scene.update(route="manim", template=template)
    scene["steps"][0]["latex"] = formula
    assert check_board(parse_storyboard(raw))[0]["rule"] != "unverified"
    scene["steps"][0]["latex"] = invalid
    with pytest.raises(StoryboardError):
        check_board(parse_storyboard(raw))


def test_reconcile(tmp_path, monkeypatch):
    ledger = BudgetLedger(tmp_path / "usage.json")
    now = time.time()
    key = ledger.reserve(.2, "tts")
    with pytest.raises(ValueError):
        ledger.reconcile(key, .1, "ref")
    monkeypatch.setattr(time, "time", lambda: now+2000)
    ledger.reconcile(key, .1, "ref")
    assert ledger.total_estimated_cny() == .1
    with pytest.raises(ValueError):
        ledger.reconcile(key, .1, "ref")


def test_edit_and_preserve_original(tmp_path):
    def runner(job, output):
        path = output / "jobs" / job["id"] / "storyboard.json"
        if job["draft"]:
            path.write_text(json.dumps(example()))
        return {"draft": job["draft"]}

    client = TestClient(create_app(tmp_path, pipeline_runner=runner))
    parent = client.post("/api/jobs", json={"topic":"计算","draft":True}).json()["id"]
    for _ in range(100):
        if client.get("/api/jobs/"+parent).json()["status"] == "done":
            break
        time.sleep(.01)
    url = "/api/jobs/"+parent+"/storyboard"
    fields = client.get(url).json()["scenes"]
    body = {"parent":parent, "fields":fields}
    assert client.post("/api/jobs",json=body).status_code == 422
    body["confirmed"] = True
    step = fields[0]["steps"][0]
    step["latex"] = "1+1=3"
    assert client.post("/api/jobs",json=body).status_code == 422
    step.update(latex="2+2=4", say="二加二等于四")
    child = client.post("/api/jobs", json=body).json()
    assert child["silent"] and child["id"] != parent
    assert client.get(url).json() == example()
    saved = tmp_path / "jobs" / child["id"] / "storyboard.json"
    assert json.loads(saved.read_text(encoding="utf8"))["scenes"] == fields
