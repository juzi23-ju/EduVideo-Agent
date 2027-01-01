import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.cache_policy import maintain
from app.guard import redact
from app.processes import managed_run, Cancelled


def test_local_auth_and_logs(tmp_path,monkeypatch):
    monkeypatch.setenv("EDU_ACCESS_TOKEN","access-test-secret")
    with TestClient(create_app(tmp_path)) as client:
        assert client.get("/api/jobs").status_code==401
        client.auth=("edu","access-test-secret")
        assert client.get("/api/jobs").status_code==200
        assert client.get("/api/jobs",headers={"host":"outside.invalid"}).status_code==403
        assert client.post("/api/jobs",headers={"origin":"https://outside.invalid"},json={}).status_code==403
        r=client.post("/api/jobs",content=b"x"*(2*1024**2+1))
        assert r.status_code==413 and r.headers["X-Request-ID"]
        assert client.post("/api/studio/upload",headers={"content-type":"video/mp4"},content=b"x"*40).status_code==422
    log=(tmp_path/"operations.jsonl").read_text()
    assert "access-test-secret" not in log
    assert all(json.loads(line)["id"] for line in log.splitlines())
    assert "access-test-secret" not in redact("access-test-secret")
    assert "sensitive" not in redact("Authorization: Bearer sensitive")


def test_cancellation(tmp_path):
    entered,release=threading.Event(),threading.Event()
    called=[]
    def run(job,folder):
        called.append(job["id"])
        entered.set()
        release.wait(5)
        return {}
    with TestClient(create_app(tmp_path,pipeline_runner=run)) as c:
        try:
            ids=[c.post("/api/jobs",json={"topic":"test"}).json()["id"] for _ in range(2)]
            assert entered.wait(2)
            for key in ids:
                url=f"/api/jobs/{key}/cancel"
                assert c.post(url,json={}).status_code==422
                assert c.post(url,json={"confirm":True}).status_code==200
        finally:
            release.set()
        for _ in range(100):
            if all(c.get("/api/jobs/"+i).json()["status"]=="cancelled" for i in ids):
                break
            time.sleep(.02)
        assert all(c.get("/api/jobs/"+i).json()["status"]=="cancelled" for i in ids)
        assert called==[ids[0]]


def test_quota_only_derived(tmp_path):
    root=tmp_path/"scene-cache"
    for key in ["a"*64,"b"*64]:
        folder=root/key
        folder.mkdir(parents=True)
        (folder/"index.json").write_text(json.dumps({"hashes":["c"*64]}))
        (folder/"0.mp4").write_bytes(b"data")
    (folder/"original.txt").write_text("preserve")
    assert maintain(tmp_path,0)["selected"]==1
    assert len(list(root.iterdir()))==2
    assert maintain(tmp_path,0,True)["selected"]==1
    assert list(root.iterdir())==[folder]


@pytest.mark.parametrize("cancel",[False,True])
def test_tree_shutdown(tmp_path,cancel):
    import psutil
    package=tmp_path/"app"
    package.mkdir()
    (package/"__init__.py").write_text("")
    (package/"cli.py").write_text(
        "import subprocess,sys,time,pathlib\n"
        "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(12)'])\n"
        "pathlib.Path('child.pid').write_text(str(child.pid))\n"
        "time.sleep(12)")
    env=dict(os.environ,PYTHONPATH=str(tmp_path))
    stop=threading.Event()
    timer=threading.Timer(1,stop.set)
    if cancel:
        timer.start()
    try:
        with (tmp_path/"log").open("wb") as log:
            with pytest.raises(Cancelled if cancel else subprocess.TimeoutExpired):
                managed_run([sys.executable,"-X","utf8","-m","app.cli"],cwd=tmp_path,
                            stdout=log,stderr=subprocess.STDOUT,timeout=3 if cancel else 1,env=env,stop=stop)
        pid=int((tmp_path/"child.pid").read_text())
        for _ in range(40):
            if not psutil.pid_exists(pid):
                break
            time.sleep(.05)
        assert not psutil.pid_exists(pid)
    finally:
        timer.cancel()
