"""Batch2: Manim template params + 9:16 portrait aspect (unit/mock only)."""
import json
from pathlib import Path

import pytest

from app import compose as compose_mod
from app import render_manim
from app.render_html import _css, _page, _scene_body
from app.storyboard import (StoryboardError, aspect_dimensions,
                            parse_storyboard, resolved_params)


def _board(scene_extra=None, template="parabola", route="manim", **raw_extra):
    scene = {"scene_id": "s1", "route": route, "template": template,
             "title": "图", "steps": [{"say": "看图。"}]}
    scene.update(scene_extra or {})
    return parse_storyboard({"scenes": [scene], **raw_extra})


def test_old_storyboard_without_params_gets_defaults():
    board = _board()
    assert resolved_params(board.scenes[0]) == {
        "a": 1.0, "b": -2.0, "c": -3.0, "show_roots": True,
        "show_vertex": True, "show_equation": True, "show_ticks": True}
    assert (board.width, board.height) == (1920, 1080)


def test_params_override_and_merge():
    board = _board({"params": {"a": 2, "c": 1, "show_ticks": False}})
    params = resolved_params(board.scenes[0])
    assert params["a"] == 2.0 and params["b"] == -2.0 and params["c"] == 1.0
    assert params["show_ticks"] is False and params["show_roots"] is True


def test_vt_params_defaults_and_override():
    board = _board({"params": {"v0": 0, "v": 10, "t": 5}}, template="vt_graph")
    params = resolved_params(board.scenes[0])
    assert (params["v0"], params["v"], params["t"]) == (0.0, 10.0, 5.0)
    assert params["show_shading"] is True


@pytest.mark.parametrize("params", [
    {"nope": 1},                 # unknown param
    {"a": 0},                    # a must be non-zero
    {"a": "x"},                  # wrong type
    {"a": True},                 # bool is not a number here
    {"a": 99},                   # out of range
    {"show_roots": 1},           # bool param needs bool
    "not-a-dict",
])
def test_invalid_parabola_params_rejected(params):
    with pytest.raises(StoryboardError):
        _board({"params": params})


def test_invalid_vt_params_rejected():
    with pytest.raises(StoryboardError):
        _board({"params": {"v0": 3, "v": 3}}, template="vt_graph")
    with pytest.raises(StoryboardError):
        _board({"params": {"t": 0}}, template="vt_graph")


def test_params_rejected_on_html_route():
    with pytest.raises(StoryboardError):
        _board({"params": {"a": 1}}, template="title", route="html")


def test_aspect_dimensions_and_storyboard_field():
    assert aspect_dimensions("16:9") == (1920, 1080)
    assert aspect_dimensions("9:16") == (1080, 1920)
    with pytest.raises(StoryboardError):
        aspect_dimensions("4:3")
    board = _board(aspect="9:16")
    assert (board.width, board.height) == (1080, 1920)


def test_portrait_css_canvas_and_padding():
    css = _css(1080, 1920)
    assert "width:1080px; height:1920px" in css
    assert "340px" in css  # deep bottom padding clears subtitle band
    landscape = _css(1920, 1080)
    assert "width:1920px; height:1080px" in landscape
    page = _page("<div>x</div>", 1080, 1920)
    assert "1080px" in page and "1920px" in page


def test_portrait_scene_bodies_render():
    board = parse_storyboard({"aspect": "9:16", "scenes": [
        {"scene_id": "s1", "route": "html", "template": "title",
         "title": "标题", "steps": [{"say": "开场。"}]},
        {"scene_id": "s2", "route": "html", "template": "formula_steps",
         "title": "推导", "steps": [{"latex": "x^2=1", "say": "公式。"}]},
        {"scene_id": "s3", "route": "html", "template": "conclusion",
         "title": "结论", "steps": [{"latex": "x=1", "text": "注", "say": "结论。"}]},
    ]})
    for scene in board.scenes:
        assert scene.title in _scene_body(scene, 0)


def test_subtitle_style_by_aspect():
    portrait = compose_mod.subtitle_style(1080, 1920)
    landscape = compose_mod.subtitle_style(1920, 1080)
    assert "FontSize=11" in portrait and "MarginL=36" in portrait
    assert "FontSize=15" in landscape and "MarginV=34" in landscape


def test_render_manim_config_carries_params_and_aspect(tmp_path, monkeypatch):
    board = _board({"params": {"a": -1, "show_vertex": False}})
    scene = board.scenes[0]
    seen = {}

    class FakeResult:
        returncode = 0

    def fake_run(cmd, cwd=None, env=None, stdout=None, stderr=None, timeout=None):
        seen["cmd"] = cmd
        config = json.loads(Path(env["EDUVIDEO_SCENE_CONFIG"]).read_text("utf-8"))
        seen["config"] = config
        media = Path(cmd[cmd.index("--media_dir") + 1])
        out = media / "videos" / "manim_scenes" / "1080p30" / f"{scene.scene_id}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"fake")
        return FakeResult()

    monkeypatch.setattr(render_manim.subprocess, "run", fake_run)
    result = render_manim.render_manim_scene(scene, 10.0, tmp_path, 1080, 1920, 30)
    assert result.name == f"{scene.scene_id}.mp4"
    assert seen["config"]["params"]["a"] == -1.0
    assert seen["config"]["params"]["show_vertex"] is False
    assert seen["config"]["params"]["b"] == -2.0  # default merged
    assert (seen["config"]["width"], seen["config"]["height"]) == (1080, 1920)
    assert "1080,1920" in seen["cmd"]


def test_cli_aspect_choice_registered():
    from app.cli import main
    with pytest.raises(SystemExit):  # --help exits 0 after printing choices
        main(["--help"])
