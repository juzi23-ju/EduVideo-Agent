import time
from fastapi.testclient import TestClient

from app.main import create_app


def done(client, body):
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 202, response.text
    path = "/api/jobs/" + response.json()["id"]
    for _ in range(100):
        job = client.get(path).json()
        if job["status"] == "done":
            return path, job
        time.sleep(.02)
    raise AssertionError(job)


def test_creator_resume_and_version(tmp_path):
    def runner(job, output):
        return {"video": "test.mp4"}

    with TestClient(create_app(tmp_path, pipeline_runner=runner)) as c:
        assert "完整链路" in c.get("/").text
        assert "教学视频工作台" in c.get("/studio").text
        path, original = done(c, {"topic": "测试", "manuscript": "第一句。第二句。"})
        scenes = c.get(path + "/storyboard").json()["scenes"]
        state = dict(step=1, scenes=scenes, log=[dict(at=1, name="脚本确认")])
        assert c.post(path + "/approval", json=state).is_success
        assert c.get(path + "/approval").json() == state
        body = dict(confirmed=True, parent=original["id"], fields=scenes[::-1],
                    aspect="9:16", order=[1, 0])
        assert c.post("/api/jobs", json=dict(body, order=[0, 0])).status_code == 422
        child, job = done(c, body)
        assert job["aspect"] == "9:16"
        assert c.get(child + "/storyboard").json()["scenes"][0]["steps"][0]["say"] == "第二句。"
        assert c.get(child + "/trace").json()["previous"][0]["events"][-1]["name"] == "脚本确认"
        assert c.get(path + "/storyboard").json()["scenes"] == scenes


def test_creator_auto_manuscript(tmp_path):
    with TestClient(create_app(tmp_path, pipeline_runner=lambda j, o: {"ok": True})) as c:
        body = dict(topic="讲解", manuscript="第一句。", render=True)
        assert done(c, body)[1]["draft"]
        _, created = done(c, dict(body, confirmed=True, silent=False))
        assert not created["draft"] and created["result"]["ok"]


def test_video_favorites_survive_restart(tmp_path):
    import os
    for i in range(3):
        video = tmp_path / f"video-{i}.mp4"
        video.write_bytes(b"video")
        os.utime(video, (1700000000 + i, 1700000000 + i))
    data = {"name": "video-0.mp4", "favorite": True}
    with TestClient(create_app(tmp_path)) as c:
        assert c.post("/api/videos/favorite", json=data).is_success
        assert c.post("/api/videos/favorite", json=data).is_success
        assert c.post("/api/videos/favorite", json=dict(data, name="../bad.mp4")).status_code == 422
    with TestClient(create_app(tmp_path)) as c:
        videos = c.get("/api/videos").json()
        assert [v["modified"] for v in videos] == [1700000002, 1700000001, 1700000000]
        assert [v["favorite"] for v in videos] == [False, False, True]
        assert c.post("/api/videos/favorite", json=dict(data, favorite=False)).is_success
        assert not any(v["favorite"] for v in c.get("/api/videos").json())
