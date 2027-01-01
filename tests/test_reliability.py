import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.budget import BudgetLedger, BudgetExceeded
from app.main import create_app
from app.materials import match_background
from app.storyboard import parse_storyboard, StoryboardError
from app.vision_review import parse_verdict
from app import scene_cache


def test_parallel_reservations_and_migration(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text(json.dumps({"entries": [{"estimated_cny": .5}],
                                "total_estimated_cny": .5}))

    def run(i):
        ledger = BudgetLedger(path)
        try:
            ticket = ledger.reserve(.125, "tts")
        except BudgetExceeded:
            return False
        ledger.record(ticket, "tts", "test", .125)
        return True

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(run, range(16))) == 4
    data = json.loads(path.read_text())
    assert data["total_estimated_cny"] == 1
    assert not data["pending"]
    assert len(data["entries"]) == 5


def test_pending_survives_restart(tmp_path):
    path = tmp_path / "usage.json"
    BudgetLedger(path).reserve(.9, "test")
    with pytest.raises(BudgetExceeded):
        BudgetLedger(path).reserve(.2, "test")


def test_invalid_model_data():
    assert not parse_verdict('{"pass":"false","issues":[]}')["pass"]
    with pytest.raises(StoryboardError, match="unsafe"):
        parse_storyboard({"scenes": [{"scene_id": "../bad"}]})


def test_job_input(tmp_path):
    client = TestClient(create_app(tmp_path, pipeline_runner=lambda *_: {}))
    for body in ([], {"topic": "x", "duration": 0}, {"topic": ["x"]},
                 {"topic": "x", "subject": 3}):
        assert client.post("/api/jobs", json=body).status_code == 422
    assert "innerHTML" not in client.get("/").text


def test_cache_corruption_and_match(tmp_path):
    file = tmp_path / "image.png"
    file.write_bytes(b"test")
    item = dict(id=1, path=str(file), description="湖泊", tags=["水循环"])
    assert match_background([item], "认识水循环") == item
    assert match_background([item], "无关") is None
    cache = tmp_path / "cache"
    scene_cache.publish(cache, [file], {})
    assert scene_cache.restore(cache, 1)
    (cache / "0.mp4").write_bytes(b"broken")
    assert scene_cache.restore(cache, 1) is None
