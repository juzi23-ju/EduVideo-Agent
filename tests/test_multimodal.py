import json
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app import multimodal as mm, studio
from app.main import create_app


def library(project):
    (project/"data").mkdir()
    Image.new("RGB",(80,60),"red").save(project/"sample.png")
    db=sqlite3.connect(project/"data/materials.db")
    db.execute("CREATE TABLE materials(path,description,tags,kind)")
    db.execute("INSERT INTO materials VALUES ('sample.png','圆的方程','[\"数学\"]','image')")
    db.commit()
    db.close()


def test_local_sync(tmp_path):
    library(tmp_path)
    for _ in range(2):
        assert mm.sync_images(tmp_path,tmp_path)["imported"]==1
    item,=studio.shots(tmp_path)
    assert studio.shot_path(tmp_path,item["id"]).suffix==".jpg"
    assert studio.manuscript("数学","测试",[item])["scenes"][0]["shot"]==item["id"]


def test_mixed_search(tmp_path,monkeypatch):
    app=create_app(tmp_path)
    client=TestClient(app)
    base="/api/studio/retrieval/"
    assert client.post(base+"index",json={}).status_code==422
    assert client.post(base+"search",json={"query":"夹角"}).status_code==422
    root=tmp_path/"studio"
    library(tmp_path)
    mm.sync_images(root,tmp_path)
    folder=root/("a"*32)
    folder.mkdir()
    key=folder.name+"-01"
    (folder/(key+".jpg")).write_bytes(b"frame")
    (folder/"meta.json").write_text(json.dumps(dict(kind="asset",shots=[dict(id=key,tags=["几何"])])))
    sent=[]
    def fake(kind,raw,ledger):
        sent.append((kind,raw))
        return [1,0] if raw in (b"frame","夹角".encode()) else [0,1]
    monkeypatch.setattr(mm,"encode",fake)
    for _ in range(2):
        assert client.post(base+"index",json={"confirm":True}).json()["indexed"]==2
        results=client.post(base+"search",json={"query":"夹角","confirm":True}).json()
        assert results[0]["id"]==key
    assert len(sent)==5
    raw=studio.manuscript("夹角","示例")
    app.state.retrieve("match",{"confirm":True},raw)
    assert raw["scenes"][0]["shot"]==key
    assert len(sent)==5


def test_cloud_contract(tmp_path,monkeypatch):
    monkeypatch.setenv("BAILIAN_API_KEY","test-only")
    vector=[1.0]*2560
    def send(url,**kwargs):
        assert url==mm.URL
        assert kwargs["json"]["input"]["contents"]==[{"image":"data:image/jpeg;base64,YWJj"}]
        return SimpleNamespace(raise_for_status=lambda:None,json=lambda:dict(
            output={"embeddings":[{"embedding":vector}]},usage={"input_tokens":10,"image_tokens":200}))
    monkeypatch.setattr(mm.httpx,"post",send)
    index=mm.Index(tmp_path,tmp_path/"ledger.json")
    assert index.vector("image",b"abc",True)==vector
    assert index.ledger.total_estimated_cny()==pytest.approx(.000367)
    vector.pop()
    with pytest.raises(ValueError):
        mm.encode("image",b"abc",index.ledger)
    assert not index.ledger.snapshot()["pending"]
