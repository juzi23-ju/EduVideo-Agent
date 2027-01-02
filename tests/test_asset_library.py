import io
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app import diagrams, studio, asset_library


def test_generated_asset_lifecycle(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        assert "我的素材" in c.get("/assets").text
        params=dict(prompt="生成太阳系八大行星位置图",kind="image")
        r=c.post("/api/assets/generate",json=params).json()
        assert not r["reused"]
        assert c.post("/api/assets/generate",json=params).json()["reused"]
        key=r["item"]["id"]
        assert c.get("/api/assets/file/"+key).headers["content-type"]=="image/jpeg"
        assert c.post("/api/assets/star/"+key,json={"favorite":True}).is_success
        (tmp_path/"studio"/"active-images.json").write_text("{}")
        item,=c.get("/api/assets").json()
        assert item["favorite"]
        assert c.get("/api/studio/shots?q=八大行星").json()[0]["id"]==key
        assert c.post("/api/assets/generate",json=dict(params,prompt="未知")).status_code==422
        assert c.post("/api/assets/image?title=test",content=b"bad").status_code==422
        buf=io.BytesIO()
        Image.new("RGB",(100,100),"green").save(buf,"PNG")
        assert c.post("/api/assets/image?title=test",content=buf.getvalue()).is_success
        assert len(c.get("/api/assets").json())==2


def test_supplement(tmp_path):
    root=tmp_path/"studio"
    raw=studio.manuscript("开始上课。","物理")
    log=[]
    asset_library.supplement(root,raw,"太阳系",log.append)
    assert raw["scenes"][0]["shot"]
    assert "生成素材" in log[-1]
    another=studio.manuscript("这是太阳系。","物理")
    asset_library.supplement(root,another,"太阳系",log.append)
    assert another["scenes"][0]["shot"]==raw["scenes"][0]["shot"]
    assert len(another["scenes"])==1


def test_template_frames():
    for topic in diagrams.TOPICS:
        for t in (None,.4):
            assert diagrams.draw_frame(topic,t).size==(1280,720)



def test_web_generation_starts_only_default_local_service(monkeypatch):
    import json
    from app.comfyui_client import ComfyClient, ComfyError, ComfyNotRunning
    import pytest

    launches = []
    models = []
    def transport(method, path, body):
        if not launches:
            raise ComfyNotRunning("offline")
        if path == "/system_stats":
            return 200, b"{}"
        return 200, json.dumps({"CheckpointLoaderSimple":{"input":{"required":{"ckpt_name":[models]}}}}).encode()

    monkeypatch.setattr(ComfyClient, "_launch", lambda self: launches.append(self.base_url))
    with pytest.raises(ComfyError, match="手动启动"):
        ComfyClient("http://127.0.0.1:9000", transport=transport).prepare_web_generation()
    client = ComfyClient("http://127.0.0.1:8188", transport=transport)
    with pytest.raises(ComfyError, match="缺少模型"):
        client.prepare_web_generation()
    models.append(client.checkpoint)
    client.prepare_web_generation()
    assert launches == [client.base_url]
