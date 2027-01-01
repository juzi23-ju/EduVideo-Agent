import json
from pathlib import Path
import sqlite3
from PIL import Image
from app import studio, editing, knowledge, multimodal as mm
from app.asr_bailian import parse_sentence
from app.materials import MaterialLibrary, FakeEmbeddingProvider
from app.skills import Skills


def test_word_cuts_and_review():
    raw = dict(text="甲乙丙", begin_time=0, end_time=3000)
    kept = editing.timeline(3, [dict(start=1,end=2)])
    notes = []
    text = editing.retime([parse_sentence(raw)], kept, notes)
    assert "甲乙丙" not in text and "[字幕待校对]" in text
    assert notes[0]["source_ms"] == [0,3000]
    raw["words"] = [dict(text=t,begin_time=i*1000,end_time=(i+1)*1000)
                    for i,t in enumerate("甲乙丙")]
    notes.clear()
    text = editing.retime([parse_sentence(raw)], kept, notes)
    assert not notes and "甲" in text and "丙" in text and "乙" not in text
    assert "00:00:01,000 --> 00:00:02,000" in text
    text = editing.retime([parse_sentence(raw)], editing.timeline(3,[dict(start=.9,end=2)]), notes)
    assert notes and "甲" not in text and "丙" in text


def test_mixed_models_and_dimensions(tmp_path):
    lib = MaterialLibrary(tmp_path/"db", FakeEmbeddingProvider())
    try:
        for name in "abc":
            lib.add(name+".jpg","图示")
        lib._conn.execute("UPDATE materials SET model='foreign' WHERE path='a.jpg'")
        lib._conn.execute("UPDATE materials SET embedding='[1]' WHERE path='b.jpg'")
        assert [x["path"] for x in lib.search("图示")] == ["c.jpg"]
    finally:
        lib.close()


def test_single_character():
    assert [r["line"] for r in knowledge.retrieve("圆明园的历史\n圆的方程", "圆")] == [2]
    assert knowledge.retrieve("力的作用", "力")
    item = dict(tags=["圆"],id="a")
    assert studio.rank("圆的方程",[item])
    assert not studio.rank("回到圆明园",[item])


def test_routing():
    for topic in ("圆明园的历史","汤圆","花好月圆"):
        assert len(Skills(dict(topic=topic)).selected)==2
    assert len(Skills(dict(topic="几何图像",subject="高中历史")).selected)==2
    assert "coordinate-plotting" in Skills(dict(topic="圆的方程")).selected
    assert "formula-animation" in Skills(dict(topic="自由落体")).selected
    assert "math-teaching" in Skills(dict(topic="圆明园",subject="历史",
                                        skill_modes={"math-teaching":"on"})).selected


def test_replacement_deactivation_and_history(tmp_path):
    (tmp_path/"data").mkdir()
    src=tmp_path/"image.jpg"
    library=MaterialLibrary(tmp_path/"data/materials.db",FakeEmbeddingProvider())
    library.add("image.jpg","圆")
    library.close()
    root=tmp_path/"studio"
    Image.new("RGB",(10,10),"red").save(src)
    mm.sync_images(root,tmp_path)
    old,=studio.shots(root)
    Image.new("RGB",(10,10),"blue").save(src)
    mm.sync_images(root,tmp_path)
    current,=studio.shots(root)
    assert old["id"] != current["id"]
    assert studio.shot_path(root,old["id"]).is_file()
    with sqlite3.connect(tmp_path/"data/materials.db") as db:
        db.execute("DELETE FROM materials")
    mm.sync_images(root,tmp_path)
    assert not list(studio.shots(root))
    assert studio.shot_path(root,current["id"]).is_file()


def test_batch_and_warm_frame_cache(tmp_path,monkeypatch):
    items=[]
    for i in range(4):
        folder=tmp_path/f"{i:032x}"
        folder.mkdir()
        key=folder.name+"-00"
        (folder/(key+".jpg")).write_bytes(bytes([i]))
        items.append(dict(id=key,tags=["圆"]))
    index=mm.Index(tmp_path,tmp_path/"ledger")
    calls=[]
    def encode(kind,raw,ledger):
        calls.append(kind)
        return [1,0]
    monkeypatch.setattr(mm,"encode",encode)
    assert index.load(items,True)==4
    assert calls.count("text")==1 and calls.count("image")==4
    def unexpected(path):
        raise AssertionError("unexpected frame read")
    monkeypatch.setattr(Path,"read_bytes",unexpected)
    assert index.load(items)==4
    assert len(index.search("圆"))==4
