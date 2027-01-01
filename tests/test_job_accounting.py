import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main, multimodal
from app.budget import BudgetLedger, BudgetExceeded, billing_scope, billing_summary


def wait_job(client, key):
    for _ in range(200):
        job = client.get("/api/jobs/"+key).json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(.02)
    pytest.fail("worker timeout")


def test_busy_no_retrieval(tmp_path):
    release = threading.Event()
    calls = []
    app = main.create_app(tmp_path, pipeline_runner=lambda *_: release.wait(5))
    app.state.retrieve = lambda *args: calls.append(1)
    with TestClient(app) as c:
        try:
            for i in range(4):
                assert c.post("/api/jobs", json={"topic":"数学","draft":True}).status_code == 202
            payload = dict(topic="历史", manuscript="讲解。", multimodal=True, confirm=True)
            assert c.post("/api/jobs", json=payload).status_code == 429
            assert calls == []
        finally:
            release.set()


def test_exclusive_owner(tmp_path):
    release = threading.Event()
    started = threading.Event()
    def run(*args):
        started.set()
        release.wait(5)
        return {}
    with TestClient(main.create_app(tmp_path, pipeline_runner=run)) as c:
        key = c.post("/api/jobs", json={"topic":"数学","draft":True}).json()["id"]
        try:
            assert started.wait(2)
            app = main.create_app(tmp_path)
            with pytest.raises(RuntimeError, match="独占"):
                with TestClient(app):
                    pass
            path = tmp_path/"jobs"/key/"status.json"
            assert json.loads(path.read_text(encoding="utf8"))["status"] == "running"
        finally:
            release.set()
        assert wait_job(c,key)["status"] == "done"
    with TestClient(main.create_app(tmp_path)) as c:
        assert c.get("/api/jobs/"+key).json()["status"] == "done"


def test_retrieval_retry_costs(tmp_path):
    ledger = BudgetLedger(tmp_path/"custom.json")
    app = main.create_app(tmp_path, ledger_path=ledger.ledger_path)
    calls = []
    def retrieve(action, body, board, **kwargs):
        assert body["confirm"] is True
        calls.append(action)
        if len(calls)==1:
            raise ValueError("temporary")
        ledger.record(ledger.reserve(.01,"multimodal"),"multimodal","mock",.02)
        board["scenes"][0]["match"] = ["test"]
    app.state.retrieve = retrieve
    with TestClient(app) as c:
        payload = dict(topic="数学",manuscript="函数图像",multimodal=True)
        assert c.post("/api/jobs",json=payload).status_code == 422
        key = c.post("/api/jobs",json=dict(payload,confirm=True)).json()["id"]
        assert wait_job(c,key)["status"] == "failed"
        retry = c.post("/api/jobs",json=dict(retry=key,confirmed=True)).json()["id"]
        job = wait_job(c,retry)
        assert job["status"] == "done"
        assert job["billing"]["over_reservations"] == 1
        assert job["billing"]["by_kind"] == {"multimodal":.02}
        assert c.get("/api/jobs/"+key).json()["billing"]["estimated_cny"] == 0
        assert c.get("/api/jobs/"+retry+"/storyboard").json()["scenes"][0]["match"] == ["test"]
        assert calls == ["match","match"]


def test_scopes_and_pending(tmp_path,monkeypatch):
    ledger = BudgetLedger(tmp_path/"charges.json")
    with billing_scope("a","take1"):
        ledger.record(ledger.reserve(.1,"tts"),"tts","mock",.1)
    with billing_scope("a","take2"):
        ledger.record(ledger.reserve(.2,"tts"),"tts","mock",.2)
    with billing_scope("b"):
        monkeypatch.setenv("BAILIAN_API_KEY","mock")
        def fail(*a,**kw):
            raise httpx.ReadTimeout("offline")
        monkeypatch.setattr(multimodal.httpx,"post",fail)
        with pytest.raises(httpx.ReadTimeout):
            multimodal.encode("text",b"x",ledger)
    data=ledger.snapshot()
    assert billing_summary(data,"a")["estimated_cny"] == .3
    assert billing_summary(data,"a","take2")["by_kind"] == {"tts":.2}
    assert billing_summary(data,"b")["pending_cny"] == .002
    assert billing_summary(data,"b")["estimated_cny"] == 0
    with pytest.raises(BudgetExceeded):
        ledger.reserve(.7,"test")



def test_custom_ledger_child(tmp_path, monkeypatch):
    import subprocess
    import sys
    from types import SimpleNamespace
    folder = tmp_path/"jobs"/"child"
    folder.mkdir(parents=True)
    path = tmp_path/"custom.json"
    launch = subprocess.run

    def local_child(cmd, **kw):
        code = ("from app.budget import BudgetLedger,ledger_file;"
                "l=BudgetLedger(ledger_file('unused'));"
                "l.record(l.reserve(.01,'test'),'test','mock',.01)")
        launch([sys.executable, "-c", code], cwd=kw["cwd"], env=kw["env"], check=True)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(main,"managed_run",local_child)
    job = dict(id="child",topic="离线",duration=80,aspect="16:9",draft=True)
    main._default_runner(job,tmp_path,path)
    assert billing_summary(BudgetLedger(path).snapshot(),"child")["by_kind"] == {"test":.01}
