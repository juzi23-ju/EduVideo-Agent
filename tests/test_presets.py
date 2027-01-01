from fastapi.testclient import TestClient
from app.main import create_app
from app.presets import PRESETS, palette, style
from app.scene_cache import fingerprint
from app.storyboard import Scene, Step


def test_preset_api_and_retry(tmp_path):
    import time
    def runner(job, root):
        raise RuntimeError("test")
    client = TestClient(create_app(tmp_path, pipeline_runner=runner))
    assert client.post("/api/jobs", json={"demo":"circle","preset":"bad"}).status_code == 422
    job = client.post("/api/jobs",json={"demo":"circle","preset":"chalk"}).json()
    assert job["preset"] == "chalk"
    for _ in range(100):
        if client.get("/api/jobs/"+job["id"]).json()["status"] == "failed":
            break
        time.sleep(.01)
    retry = client.post("/api/jobs",json={"retry":job["id"],"confirmed":True}).json()
    assert retry["preset"] == "chalk"


def test_preset_cache_and_colors():
    scene = Scene("s","html","title","标题",[Step("讲解")])
    assert len({fingerprint(scene,[2],(1920,1080,30,k)) for k in PRESETS}) == len(PRESETS)
    for name in PRESETS:
        assert style(name) == "" if name == "classic" else palette(name)["bg"] in style(name)
