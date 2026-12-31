import json
from pathlib import Path

import pytest

from app.storyboard import StoryboardError, load_storyboard, parse_storyboard
from app.subtitles import build_srt
from app.tts_fake import FakeTtsProvider, estimate_duration

ROOT = Path(__file__).resolve().parents[1]


def test_example_storyboard_loads():
    board = load_storyboard(ROOT / "examples" / "quadratic" / "storyboard.json")
    assert [s.route for s in board.scenes] == ["html", "html", "manim", "html"]
    assert board.width == 1920 and board.height == 1080


def test_storyboard_rejects_bad_route():
    raw = {"scenes": [{"scene_id": "s1", "route": "ppt", "template": "title",
                       "title": "t", "steps": [{"say": "hi"}]}]}
    with pytest.raises(StoryboardError):
        parse_storyboard(raw)


def test_storyboard_rejects_dollar_latex_and_missing_say():
    raw = {"scenes": [{"scene_id": "s1", "route": "html", "template": "formula_steps",
                       "title": "t", "steps": [{"latex": "$x^2$", "say": "hi"}]}]}
    with pytest.raises(StoryboardError):
        parse_storyboard(raw)
    raw["scenes"][0]["steps"] = [{"latex": "x^2"}]
    with pytest.raises(StoryboardError):
        parse_storyboard(raw)


def test_duration_estimate_monotonic_and_minimum():
    assert estimate_duration("好") >= 1.2
    short = estimate_duration("求根公式")
    long = estimate_duration("求根公式的推导过程需要用到配方法这一步很关键")
    assert long > short > 0


def test_fake_tts_writes_wav_with_estimated_duration(tmp_path):
    import wave
    provider = FakeTtsProvider(tmp_path)
    path = Path(provider.synthesize_sentence("一元二次方程的求根公式", voice="fake"))
    assert path.exists()
    with wave.open(str(path)) as w:
        seconds = w.getnframes() / w.getframerate()
    assert abs(seconds - estimate_duration("一元二次方程的求根公式")) < 0.05
    # cache: same sentence returns same file
    assert provider.synthesize_sentence("一元二次方程的求根公式", voice="fake") == str(path)


def test_srt_timeline_cumulative():
    srt = build_srt([("第一句", 2.0), ("第二句", 3.5)])
    assert "00:00:00,000 --> 00:00:02,000" in srt
    assert "00:00:02,000 --> 00:00:05,500" in srt
    assert "第一句" in srt and "第二句" in srt


def test_bad_latex_is_rejected_before_render():
    katex = ROOT / "assets" / "katex" / "katex.min.js"
    if not katex.exists():
        pytest.skip("KaTeX not vendored yet")
    from app.render_html import HtmlRenderer, LatexError
    with HtmlRenderer() as renderer:
        renderer.validate([r"x = \frac{-b \pm \sqrt{b^2-4ac}}{2a}"])  # good formula passes
        with pytest.raises(LatexError):
            renderer.validate([r"\frac{1}{"])  # unclosed brace must be caught


def test_physics_storyboard_loads_with_kicker():
    board = load_storyboard(ROOT / "examples" / "physics-vt" / "storyboard.json")
    assert [s.route for s in board.scenes] == ["html", "html", "manim", "html", "html"]
    assert board.scenes[0].kicker == "EDUVIDEO · 物理推导"
    assert board.scenes[2].template == "vt_graph"


def test_manim_template_registry_consistent():
    from app.render_manim import TEMPLATE_SCENES
    from app.storyboard import MANIM_TEMPLATES
    assert set(TEMPLATE_SCENES) == MANIM_TEMPLATES
    scenes_src = (ROOT / "app" / "manim_scenes.py").read_text(encoding="utf-8")
    for cls in TEMPLATE_SCENES.values():
        assert f"class {cls}" in scenes_src
