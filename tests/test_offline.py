import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app import cli


def wait(client, key):
    for _ in range(100):
        job = client.get("/api/jobs/" + key).json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(.01)
    pytest.fail("worker timeout")


def test_demo_retry_keeps_snapshot(tmp_path):
    calls = []
    def runner(job, output):
        calls.append((output / "jobs" / job["id"] / "storyboard.json").read_bytes())
        if len(calls) == 1:
            raise RuntimeError("interrupted")
        assert job["demo"] == "circle" and not job["semantic"] and not job["vision"]
        return {"ok": True}

    client = TestClient(create_app(tmp_path, pipeline_runner=runner))
    assert client.post("/api/jobs", json={"demo":"../bad"}).status_code == 422
    job = client.post("/api/jobs", json={"demo":"circle", "vision":True,
                                         "semantic":True}).json()
    key = job["id"]
    assert wait(client, key)["status"] == "failed"
    assert client.post("/api/jobs",json={"retry":key}).status_code == 422
    retry = client.post("/api/jobs",json={"retry":key,"confirmed":True}).json()
    assert retry["id"] != key and retry["retry_of"] == key
    assert wait(client, retry["id"])["status"] == "done"
    assert calls[0] == calls[1]
    assert client.post("/api/jobs",json={"retry":retry["id"],"confirmed":True}).status_code == 409


def test_restart_keeps_other_jobs(tmp_path):
    for key in ("one","broken"):
        folder = tmp_path / "jobs" / key
        folder.mkdir(parents=True)
        data = dict(id=key,topic="test",status="running",duration=80,subject=None,
                    aspect="16:9",created_at="2026",parent=None,draft=False,silent=False)
        (folder / "status.json").write_text(json.dumps(data) if key=="one" else "{")
    app = create_app(tmp_path, pipeline_runner=lambda *_: {})
    assert json.loads((tmp_path/"jobs/one/status.json").read_text())["status"] == "running"
    with TestClient(app) as client:
        assert client.get("/api/jobs/one").json()["status"] == "failed"
        assert len(client.get("/api/jobs").json()) == 1


@pytest.mark.parametrize("flag", ["--review","--repair-review","--semantic-images"])
def test_no_remote_flag_in_local_mode(flag):
    with pytest.raises(SystemExit):
        cli.main(["board.json","--tts","local",flag])


def test_mixed_cache_uses_silence_for_entire_board(tmp_path,monkeypatch):
    from app.tts_bailian import BailianTtsProvider
    from app.tts_fake import FakeTtsProvider
    from app.textnorm import normalize_for_speech
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    board = tmp_path / "storyboard.json"
    raw = dict(scenes=[dict(scene_id="a",template="title",route="html",title="test",
                    steps=[dict(say="first"),dict(say="second")])])
    board.write_text(json.dumps(raw))
    provider = BailianTtsProvider(tmp_path / "output" / "tts-cache")
    provider._cache_path(normalize_for_speech("first"),cli.DEFAULT_VOICE).write_bytes(b"clip")
    monkeypatch.setattr(cli.compose_mod,"probe_duration",lambda _:1)
    monkeypatch.setattr(BailianTtsProvider,"synthesize_sentence",lambda *a, **kw: pytest.fail("remote"))
    heard = []
    def fake(self, text, **kw):
        heard.append(text)
        return "fake.wav"
    monkeypatch.setattr(FakeTtsProvider,"synthesize_sentence",fake)
    class Stop(Exception):
        pass
    def stop(*a):
        raise Stop()
    monkeypatch.setattr(cli,"HtmlRenderer",stop)
    with pytest.raises(Stop):
        cli.main([str(board),"--tts","local"])
    assert heard == ["first","second"]


def test_legacy_audio_lookup_is_offline_only(tmp_path):
    from app.tts_bailian import BailianTtsProvider, DEFAULT_VOICE
    from app.textnorm import normalize_for_speech
    provider = BailianTtsProvider(tmp_path)
    text = "公比是 1"
    legacy = provider._cache_path(text, DEFAULT_VOICE)
    normalized = provider._cache_path(normalize_for_speech(text), DEFAULT_VOICE)
    assert legacy != normalized
    legacy.write_bytes(b"first")
    assert provider.cached_audio(text) == legacy
    normalized.write_bytes(b"new")
    assert provider.cached_audio(text) == normalized
