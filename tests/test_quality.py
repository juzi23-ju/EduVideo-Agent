import json

import pytest

from app.materials import MaterialLibrary, semantic_background
from app.math_checks import check_board
from app.storyboard import parse_storyboard, StoryboardError
from app.subtitles import split_captions
from app.quality import metrics, repair_targets, repair_once


def test_split_preserves_audio():
    text = "先找圆心，再确定半径，最后写出圆的方程。" * 3
    cues = split_captions([(text, 13.47), ("结束", 2)], 18)
    assert len(cues) > 2
    assert "".join(t for t, _ in cues[:-1]) == text
    assert sum(d for _, d in cues[:-1]) == pytest.approx(13.47)
    assert min(d for _, d in cues) >= .849
    assert cues[-1] == ("结束", 2)


def test_circle_expansion():
    scene = dict(scene_id="s1", route="manim", template="geometry_circle",
                 title="圆", params=dict(center_x=3, center_y=2, radius=5),
                 steps=[dict(say="展开", latex="x^2+y^2-6x-4y-12=0")])
    assert check_board(parse_storyboard({"scenes":[scene]}))[0]["rule"] == "circle_general"
    scene["steps"][0]["latex"] = "x^2+y^2-6x-4y+12=0"
    with pytest.raises(StoryboardError):
        check_board(parse_storyboard({"scenes":[scene]}))


def test_semantic_threshold_and_model(tmp_path):
    class Provider:
        model = "test"
        def embed_texts(self, texts):
            return [[0, 1] if t == "other" else [1, 0] for t in texts]
    lib = MaterialLibrary(tmp_path / "db", Provider())
    try:
        file = tmp_path / "a.png"
        file.write_bytes(b"data")
        lib.add(file, "image")
        assert semantic_background(lib, "match")["score"] == 1
        assert semantic_background(lib, "other") is None
        lib.provider.model = "different"
        assert semantic_background(lib, "match") is None
    finally:
        lib.close()


def test_metrics_do_not_imply_pass():
    report = dict(math_checks=[], duration_seconds=10, planned_seconds=10.3,
                  actual_deviation_pct=None)
    assert metrics(report)["parts"] == dict(timeline=0, duration=None,
                                          visual=None, formula_coverage=None)


def test_only_occlusions():
    frames = [{"scene_id":str(i), "pass":False, "issues":[{"type":t} for t in issues]}
              for i, issues in enumerate([["subtitle_occlusion"], ["mismatch"],
                                          ["subtitle_occlusion", "overflow"], []])]
    assert repair_targets({"frames":frames}) == {"0"}


@pytest.mark.parametrize("passed", [True, False])
def test_repair_retains_original_on_rejection(monkeypatch, tmp_path, passed):
    from app import quality
    original = tmp_path / "demo.mp4"
    original.write_bytes(b"before")
    srt = tmp_path / "subtitles.srt"
    srt.write_text("text")
    review = {"pass": False, "frames": [{"scene_id":"a","pass":False,
              "issues":[{"type":"subtitle_occlusion"}]}, {"scene_id":"b","pass":True}]}
    (tmp_path/"review-frames.json").write_text(json.dumps(review))
    monkeypatch.setattr(quality, "protect_subtitles", lambda *a: [])
    monkeypatch.setattr(quality.compose, "compose", lambda *a: a[3].write_bytes(b"after"))
    monkeypatch.setattr(quality.compose, "probe_duration", lambda *a: 10)
    def recheck(path, items, *args):
        assert items == [{"scene_id":"a"}]
        return {"pass":passed,"frames":[{"scene_id":"a","pass":passed}]}
    monkeypatch.setattr(quality, "review_video", recheck)
    result, fixes = repair_once(review, [{"scene_id":"a"},{"scene_id":"b"}],
        None, tmp_path, original, [], {}, [], srt, 640, 360, tmp_path/"log")
    assert result["pass"] == bool(fixes) == passed
    assert original.read_bytes() == (b"after" if passed else b"before")
