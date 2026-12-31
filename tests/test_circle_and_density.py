"""Circle template + formula_steps density scaling (mock/unit only).

Regression for the 2026-12-31 unified verification: a 7-step
formula_steps page overflowed into the subtitle band, and the script
generator drew geometry_triangle for a circle topic because no circle
template existed.
"""
import re

import pytest

from app.render_html import _css, _scene_body, formula_density
from app.render_manim import TEMPLATE_SCENES
from app.scriptgen import SYSTEM_PROMPT
from app.storyboard import (MANIM_TEMPLATES, StoryboardError,
                            circle_geometry, parse_storyboard,
                            resolved_params)


def _formula_scene(step_count):
    return parse_storyboard({"scenes": [{
        "scene_id": "s1", "route": "html", "template": "formula_steps",
        "title": "推导",
        "steps": [{"latex": f"x_{i}^2 = {i}", "say": f"第{i}步。"}
                  for i in range(step_count)]}]}).scenes[0]


def _circle_scene(params=None):
    scene = {"scene_id": "s1", "route": "manim",
             "template": "geometry_circle", "title": "圆",
             "steps": [{"say": "看圆。"}]}
    if params is not None:
        scene["params"] = params
    return parse_storyboard({"scenes": [scene]}).scenes[0]


# ---- formula density --------------------------------------------------

def test_density_thresholds():
    assert formula_density(1) == ""
    assert formula_density(5) == ""
    assert formula_density(6) == "dense-6"
    assert formula_density(7) == "dense-7"
    assert formula_density(8) == "dense-8"
    assert formula_density(12) == "dense-8"  # capped, compact fallback


def test_scene_body_carries_density_class():
    assert 'class="wrap dense-7"' in _scene_body(_formula_scene(7), 0)
    assert 'class="wrap dense-6"' in _scene_body(_formula_scene(6), 0)
    assert 'class="wrap"' in _scene_body(_formula_scene(5), 0)


def _formula_font(css, selector):
    m = re.search(r"(?m)^" + re.escape(selector) + r" \{ font-size:(\d+)px;", css)
    assert m, selector
    return int(m.group(1))


def test_dense_css_shrinks_monotonically_landscape():
    css = _css(1920, 1080)
    base = _formula_font(css, ".step .formula")
    sizes = [_formula_font(css, f".wrap.dense-{n} .step .formula")
             for n in (6, 7, 8)]
    assert base > sizes[0] > sizes[1] > sizes[2]
    # 7 steps at dense-7 must fit above the 190px subtitle reserve:
    # header (pad 46 + kicker ~44 + h1 42*1.25 + margin 18) + rows.
    h1 = _formula_font(css, ".wrap.dense-7 h1")
    header = 46 + 44 + h1 * 1.25 + 18
    row = sizes[1] * 1.3 + 2 * 7  # formula line + vertical padding
    total = header + 7 * row + 6 * 8  # gaps
    assert total < 1080 - 190


def test_dense_css_portrait_and_compact_fallback():
    css = _css(1080, 1920)
    assert ".wrap.dense-7 .step .formula" in css
    assert ".wrap.compact .step .formula" in css
    assert _formula_font(css, ".wrap.compact .step .formula") < \
        _formula_font(css, ".wrap.dense-8 .step .formula")


# ---- geometry_circle --------------------------------------------------

def test_circle_registry_consistency():
    assert "geometry_circle" in MANIM_TEMPLATES
    assert TEMPLATE_SCENES["geometry_circle"] == "GeometryCircleScene"
    assert set(TEMPLATE_SCENES) == MANIM_TEMPLATES


def test_circle_defaults_and_override():
    params = resolved_params(_circle_scene())
    assert params == {"center_x": 0.0, "center_y": 0.0, "radius": 3.0,
                      "show_center": True, "show_radius": True,
                      "show_equation": True, "show_labels": True,
                      "show_ticks": True}
    params = resolved_params(_circle_scene(
        {"center_x": 1, "center_y": -2, "radius": 5,
         "show_ticks": False}))
    assert (params["center_x"], params["center_y"],
            params["radius"]) == (1.0, -2.0, 5.0)
    assert params["show_ticks"] is False and params["show_center"] is True


@pytest.mark.parametrize("params", [
    {"radius": 0}, {"radius": -1}, {"radius": 99},
    {"center_x": "x"}, {"show_center": 1}, {"unknown": 1},
])
def test_circle_param_validation(params):
    with pytest.raises(StoryboardError):
        _circle_scene(params)


def test_circle_geometry_equation():
    geo = circle_geometry(resolved_params(_circle_scene()))
    assert geo["center"] == (0.0, 0.0) and geo["radius"] == 3.0
    assert geo["equation"] == "x² + y² = 9"
    geo = circle_geometry({"center_x": 1, "center_y": -2, "radius": 5})
    assert geo["equation"] == "(x - 1)² + (y + 2)² = 25"


def test_scriptgen_prompt_routes_circle_to_circle_template():
    assert "geometry_circle" in SYSTEM_PROMPT
    assert "绝不许用 geometry_triangle 画三角形冒充圆" in SYSTEM_PROMPT
    assert "geometry_triangle 只用于三角形主题" in SYSTEM_PROMPT
    assert "center_x/center_y" in SYSTEM_PROMPT and "radius" in SYSTEM_PROMPT
    assert "最多 6 步" in SYSTEM_PROMPT
