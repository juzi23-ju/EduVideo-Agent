import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import editing, studio
from app.knowledge import retrieve
from app.main import create_app
from app.storyboard import parse_storyboard
from app.vision_review import BailianVisionProvider


def test_import():
    board=studio.manuscript("为什么下落？忽略空气阻力。\n【公式】x=2｜所以 x 等于二。","示例")
    assert [s["kicker"] for s in board["scenes"]]==["提问","关键条件","公式"]
    assert parse_storyboard(board).scenes[-1].steps[0].latex=="x=2"
    with pytest.raises(ValueError):
        studio.manuscript("【公式】1+1=3｜错误。","测试")
    with pytest.raises(ValueError):
        studio.manuscript("【公式】abc","测试")


def test_anim():
    raw=studio.manuscript("【动画】二次函数演示｜系数从 0.5 增大到 2。","图像")
    assert parse_storyboard(raw).scenes[0].template=="parabola_sweep"


def test_match():
    items=[dict(id="a"*32+"-00",tags=["小球","重力"]),dict(id="b"*32+"-00",tags=["小球"])]
    scene=studio.manuscript("小球受重力作用。","引力",items)["scenes"][0]
    assert scene["shot"]==items[0]["id"]
    assert not studio.rank("无关",items)
    with pytest.raises(ValueError):
        studio.shot_path(Path("."),"../secret")


def test_intervals_and_timing():
    kept=editing.timeline(10,[dict(start=2,end=4),dict(start=3,end=5),dict(start=7,end=8)])
    assert kept==[dict(start=0,end=2,output=0),dict(start=5,end=7,output=2),dict(start=8,end=10,output=4)]
    rows=[dict(start_ms=2400,end_ms=3000,text="删除"),dict(start_ms=6500,end_ms=9300,text="保留")]
    text=editing.retime(rows,kept)
    assert "删除" not in text and "00:00:03,500 --> 00:00:05,300" in text


@pytest.mark.parametrize("bounds",[(0,10),(-1,2),(8,7),(9,11),(True,2),(float("nan"),3)])
def test_bad_cuts(bounds):
    with pytest.raises(ValueError):
        editing.timeline(10,[dict(start=bounds[0],end=bounds[1])])


def test_candidates(monkeypatch):
    monkeypatch.setattr(editing,"ff",lambda *a:"silence_start: 1.2\nsilence_end: 3.3")
    rows=[dict(start_ms=i*1000,end_ms=i*1000+500,text=t)
          for i,t in enumerate(["嗯","重复的话。","重复的话！"])]
    items=editing.suggestions(None,dict(audio=True,duration=4),rows)
    assert [r["reason"] for r in items]==["疑似口头禅","长停顿","连续重复句"]
    assert items[1]["start"]==1.4


def test_notes():
    assert retrieve("光合作用\n圆的方程使用半径和圆心\n三角形的面积","圆的方程")[0]["line"]==2
    assert not retrieve("地球自转","力矩")


def test_vision_tags(tmp_path):
    from PIL import Image
    file=tmp_path/"a.jpg"
    Image.new("RGB",(50,60)).save(file)
    v=BailianVisionProvider(tmp_path/"cache",chat_fn=lambda _:('["光合作用","叶片"]',{}))
    assert v.describe_tags(file)==["光合作用","叶片"]
    assert v.describe_tags(file)==["光合作用","叶片"]
    assert len(v.ledger.snapshot()["entries"])==1


def test_upload_validation(tmp_path):
    c=TestClient(create_app(tmp_path))
    assert c.post("/api/studio/upload",content=b"x").status_code==415
    assert c.post("/api/studio/upload",content=b"x",headers={"content-type":"video/mp4"}).status_code==422
    assert c.get("/api/studio/thumb/bad").status_code==404
    assert c.post("/api/knowledge",json={"text":"位移","query":"位移"}).json()[0]["line"]==1
    assert c.post("/api/jobs",json={"manuscript":" ","topic":"test"}).status_code==422


def test_lecture_draft_free(tmp_path):
    client=TestClient(create_app(tmp_path,pipeline_runner=lambda *_:pytest.fail("unexpected")))
    result=client.post("/api/jobs",json={"topic":"例题","manuscript":"为什么？","director":True})
    assert result.status_code==202 and result.json()["imported"]
    assert (tmp_path/"jobs"/result.json()["id"]/"storyboard.json").is_file()
