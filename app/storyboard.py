"""Storyboard loading and validation.

Schema follows docs/rendering-design.md section 5:
scene: {scene_id, route: html|manim, template, title, steps[]}
step:  {latex?, text?, say}  -- latex has no $ delimiters, say is narration.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

ROUTES = {"html", "manim"}
HTML_TEMPLATES = {"title", "formula_steps", "conclusion", "narrative"}
MANIM_TEMPLATES = {"parabola_sweep", "parabola", "vt_graph", "function_graph",
                   "geometry_triangle", "geometry_circle", "geometry_ellipse"}

# Canvas presets for CLI --aspect. Default stays 16:9 for old storyboards.
ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920)}


def aspect_dimensions(aspect: str) -> tuple[int, int]:
    try:
        return ASPECTS[aspect]
    except KeyError:
        raise StoryboardError(
            f"aspect must be one of {sorted(ASPECTS)}, got {aspect!r}") from None


# Manim template parameters: name -> (kind, default, min, max).
# kind is "number" or "bool". Defaults reproduce the original demos.
MANIM_PARAM_SPECS: dict[str, dict[str, tuple]] = {
    "parabola_sweep": {
        "start_a": ("number", 0.5, -3, 3),
        "end_a": ("number", 2, -3, 3),
    },
    "parabola": {
        "a": ("number", 1.0, -10.0, 10.0),
        "b": ("number", -2.0, -20.0, 20.0),
        "c": ("number", -3.0, -30.0, 30.0),
        "show_roots": ("bool", True, None, None),
        "show_vertex": ("bool", True, None, None),
        "show_equation": ("bool", True, None, None),
        "show_ticks": ("bool", True, None, None),
    },
    "vt_graph": {
        "v0": ("number", 1.5, 0.0, 20.0),
        "v": ("number", 4.5, 0.0, 30.0),
        "t": ("number", 4.0, 0.1, 60.0),
        "show_labels": ("bool", True, None, None),
        "show_area_label": ("bool", True, None, None),
        "show_equation": ("bool", True, None, None),
        "show_shading": ("bool", True, None, None),
    },
    # function_graph: y = amplitude * f(frequency*x + phase) + offset,
    # f from whitelist; poly uses coeffs [c0, c1, ...] (ascending).
    "function_graph": {
        "func_type": ("enum", "sin",
                      ("sin", "cos", "tan", "exp", "log", "sqrt", "poly"),
                      None),
        "amplitude": ("number", 1.0, -10.0, 10.0),
        "frequency": ("number", 1.0, 0.1, 10.0),
        "phase": ("number", 0.0, -6.2832, 6.2832),
        "offset": ("number", 0.0, -10.0, 10.0),
        "coeffs": ("number_list", [0.0, 0.0, 1.0], -10.0, 10.0),
        "x_min": ("number", -6.2832, -50.0, 50.0),
        "x_max": ("number", 6.2832, -50.0, 50.0),
        "show_labels": ("bool", True, None, None),
        "show_equation": ("bool", True, None, None),
        "show_ticks": ("bool", True, None, None),
    },
    # geometry_triangle: vertices A/B/C coordinates.
    "geometry_triangle": {
        "ax": ("number", 0.0, -20.0, 20.0),
        "ay": ("number", 0.0, -20.0, 20.0),
        "bx": ("number", 4.0, -20.0, 20.0),
        "by": ("number", 0.0, -20.0, 20.0),
        "cx": ("number", 0.0, -20.0, 20.0),
        "cy": ("number", 3.0, -20.0, 20.0),
        "show_labels": ("bool", True, None, None),
        "show_sides": ("bool", True, None, None),
        "show_angles": ("bool", True, None, None),
        "show_right_angle": ("bool", True, None, None),
    },
    # Centred noncircular ellipse; a is the semi-major axis and b the semi-minor.
    "geometry_ellipse": {
        "a": ("number", 5.0, 0.1, 20.0),
        "b": ("number", 4.0, 0.1, 20.0),
        "major_axis": ("enum", "x", ("x", "y"), None),
        "show_ticks": ("bool", True, None, None),
    },
    # geometry_circle: centre (center_x, center_y), radius > 0.
    "geometry_circle": {
        "center_x": ("number", 0.0, -20.0, 20.0),
        "center_y": ("number", 0.0, -20.0, 20.0),
        "radius": ("number", 3.0, 0.1, 20.0),
        "show_center": ("bool", True, None, None),
        "show_radius": ("bool", True, None, None),
        "show_equation": ("bool", True, None, None),
        "show_labels": ("bool", True, None, None),
        "show_ticks": ("bool", True, None, None),
    },
}


def validate_manim_params(template: str, params, where: str) -> dict:
    """Validate optional scene params; returns cleaned dict (given keys only)."""
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise StoryboardError(f"{where}: params must be an object")
    specs = MANIM_PARAM_SPECS[template]
    cleaned: dict = {}
    for key, value in params.items():
        if key not in specs:
            raise StoryboardError(
                f"{where}: unknown param {key!r} for template {template} "
                f"(allowed: {sorted(specs)})")
        kind, _default, lo, hi = specs[key]
        if kind == "bool":
            if not isinstance(value, bool):
                raise StoryboardError(f"{where}: param {key} must be a boolean")
            cleaned[key] = value
        elif kind == "enum":
            if value not in lo:
                raise StoryboardError(
                    f"{where}: param {key} must be one of {list(lo)}, "
                    f"got {value!r}")
            cleaned[key] = value
        elif kind == "number_list":
            if (not isinstance(value, list) or not 1 <= len(value) <= 5
                    or any(isinstance(v, bool)
                           or not isinstance(v, (int, float))
                           or not (lo <= float(v) <= hi) for v in value)):
                raise StoryboardError(
                    f"{where}: param {key} must be a list of 1-5 numbers "
                    f"in [{lo}, {hi}]")
            cleaned[key] = [float(v) for v in value]
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise StoryboardError(f"{where}: param {key} must be a number")
            value = float(value)
            if not (lo <= value <= hi):
                raise StoryboardError(
                    f"{where}: param {key}={value} out of range [{lo}, {hi}]")
            cleaned[key] = value
    merged = {k: spec[1] for k, spec in specs.items()} | cleaned
    if template == "parabola_sweep":
        if merged["start_a"] == merged["end_a"] or min(abs(merged[k]) for k in ("start_a","end_a")) < .1:
            raise StoryboardError("动画系数的起止值必须不同且绝对值不小于 0.1")
    if template == "parabola" and merged["a"] == 0:
        raise StoryboardError(f"{where}: param a must be non-zero for parabola")
    if template == "vt_graph" and merged["v"] == merged["v0"]:
        raise StoryboardError(f"{where}: params v and v0 must differ for vt_graph")
    if template == "function_graph":
        if merged["amplitude"] == 0:
            raise StoryboardError(
                f"{where}: param amplitude must be non-zero")
        if merged["x_min"] >= merged["x_max"]:
            raise StoryboardError(
                f"{where}: params x_min must be < x_max")
    if template == "geometry_ellipse" and merged["a"] <= merged["b"]:
        raise StoryboardError(f"{where}: 椭圆半长轴 a 必须大于半短轴 b")
    if template == "geometry_triangle":
        area2 = abs((merged["bx"] - merged["ax"])
                    * (merged["cy"] - merged["ay"])
                    - (merged["cx"] - merged["ax"])
                    * (merged["by"] - merged["ay"]))
        if area2 < 1e-6:
            raise StoryboardError(
                f"{where}: triangle vertices must not be collinear")
    return cleaned


def resolved_params(scene: "Scene") -> dict:
    """Template defaults merged with the scene's validated params."""
    specs = MANIM_PARAM_SPECS.get(scene.template, {})
    defaults = {k: (list(spec[1]) if isinstance(spec[1], list)
                    else spec[1]) for k, spec in specs.items()}
    return defaults | dict(scene.params)


FUNCTION_TYPES = ("sin", "cos", "tan", "exp", "log", "sqrt", "poly")


def evaluate_function(params: dict, x: float) -> float:
    """Whitelist function evaluation for function_graph (no eval/exec).

    y = amplitude * f(frequency*x + phase) + offset; poly ignores
    frequency/phase and uses coeffs ascending. Out-of-domain points
    (log/sqrt of negative, tan asymptote, exp overflow) return nan so
    the scene can break the curve there.
    """
    func = params.get("func_type", "sin")
    if func not in FUNCTION_TYPES:
        raise StoryboardError(f"unknown func_type {func!r}")
    amplitude = float(params.get("amplitude", 1.0))
    offset = float(params.get("offset", 0.0))
    if func == "poly":
        coeffs = params.get("coeffs") or [0.0, 0.0, 1.0]
        return amplitude * sum(c * x ** i for i, c in enumerate(coeffs)) + offset
    t = float(params.get("frequency", 1.0)) * x + float(params.get("phase", 0.0))
    try:
        if func == "sin":
            y = math.sin(t)
        elif func == "cos":
            y = math.cos(t)
        elif func == "tan":
            if abs(math.cos(t)) < 1e-3:
                return float("nan")
            y = math.tan(t)
        elif func == "exp":
            y = math.exp(t)
        elif func == "log":
            if t <= 0:
                return float("nan")
            y = math.log(t)
        else:  # sqrt
            if t < 0:
                return float("nan")
            y = math.sqrt(t)
    except OverflowError:
        return float("nan")
    return amplitude * y + offset


def triangle_geometry(params: dict) -> dict:
    """Side lengths / angles (degrees) for geometry_triangle params."""
    a = (float(params.get("ax", 0.0)), float(params.get("ay", 0.0)))
    b = (float(params.get("bx", 4.0)), float(params.get("by", 0.0)))
    c = (float(params.get("cx", 0.0)), float(params.get("cy", 3.0)))

    def dist(p, q):
        return math.hypot(p[0] - q[0], p[1] - q[1])

    def angle(p, vertex, q):
        v1 = (p[0] - vertex[0], p[1] - vertex[1])
        v2 = (q[0] - vertex[0], q[1] - vertex[1])
        denom = math.hypot(*v1) * math.hypot(*v2)
        cosang = max(-1.0, min(1.0,
                               (v1[0] * v2[0] + v1[1] * v2[1]) / denom))
        return math.degrees(math.acos(cosang))

    return {"points": {"A": a, "B": b, "C": c},
            "sides": {"AB": dist(a, b), "BC": dist(b, c),
                      "CA": dist(c, a)},
            "angles": {"A": angle(b, a, c), "B": angle(a, b, c),
                       "C": angle(a, c, b)}}


def _fmt_num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def circle_geometry(params: dict) -> dict:
    """Centre/radius/equation text for geometry_circle params."""
    cx = float(params.get("center_x", 0.0))
    cy = float(params.get("center_y", 0.0))
    r = float(params.get("radius", 3.0))

    def term(var: str, centre: float) -> str:
        if centre == 0:
            return f"{var}²"
        sign = "-" if centre > 0 else "+"
        return f"({var} {sign} {_fmt_num(abs(centre))})²"

    return {"center": (cx, cy), "radius": r,
            "equation": f"{term('x', cx)} + {term('y', cy)}"
                        f" = {_fmt_num(r * r)}"}


def ellipse_geometry(params: dict) -> dict:
    """Centred standard ellipse: derive focal distance rather than trusting model c."""
    a, b = float(params.get("a", 5.0)), float(params.get("b", 4.0))
    axis = params.get("major_axis", "x")
    if not 0 < b < a or axis not in ("x", "y"):
        raise StoryboardError("椭圆要求 a > b > 0，major_axis 为 x 或 y")
    c = math.sqrt((a-b)*(a+b))
    horizontal = axis == "x"
    rx, ry = (a,b) if horizontal else (b,a)
    foci = ((-c,0.),(c,0.)) if horizontal else ((0.,-c),(0.,c))
    point = (rx*math.cos(math.pi/4), ry*math.sin(math.pi/4))
    return {"a":a,"b":b,"c":c,"radii":(rx,ry),"foci":foci,"point":point,
            "equation":f"x²/{_fmt_num(rx*rx)} + y²/{_fmt_num(ry*ry)} = 1"}


class StoryboardError(ValueError):
    pass


@dataclass
class Step:
    say: str
    latex: str | None = None
    text: str | None = None


@dataclass
class Scene:
    scene_id: str
    route: str
    template: str
    title: str
    steps: list[Step] = field(default_factory=list)
    subtitle: str | None = None
    kicker: str | None = None
    shot: str | None = None
    params: dict = field(default_factory=dict)


@dataclass
class Storyboard:
    title: str
    scenes: list[Scene]
    width: int = 1920
    height: int = 1080
    fps: int = 30


def load_storyboard(path: str | Path) -> Storyboard:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_storyboard(raw)


def parse_storyboard(raw: dict) -> Storyboard:
    if not isinstance(raw, dict) or not raw.get("scenes"):
        raise StoryboardError("storyboard must contain non-empty 'scenes'")
    scenes: list[Scene] = []
    seen_ids: set[str] = set()
    for i, s in enumerate(raw["scenes"]):
        where = f"scenes[{i}]"
        scene_id = s.get("scene_id")
        import re
        if (not isinstance(scene_id, str) or not re.fullmatch(r"[\w-]{1,64}", scene_id)
                or Path(scene_id).is_reserved()):
            raise StoryboardError(f"{where}: unsafe scene_id")
        if scene_id.casefold() in seen_ids:
            raise StoryboardError(f"{where}: scene_id missing or duplicated: {scene_id!r}")
        seen_ids.add(scene_id.casefold())
        route = s.get("route")
        if route not in ROUTES:
            raise StoryboardError(f"{where} ({scene_id}): route must be one of {sorted(ROUTES)}")
        template = s.get("template")
        allowed = HTML_TEMPLATES if route == "html" else MANIM_TEMPLATES
        if template not in allowed:
            raise StoryboardError(
                f"{where} ({scene_id}): template {template!r} not allowed for route {route}")
        if not s.get("title"):
            raise StoryboardError(f"{where} ({scene_id}): title required")
        steps_raw = s.get("steps") or []
        if not steps_raw:
            raise StoryboardError(f"{where} ({scene_id}): steps must be non-empty")
        steps: list[Step] = []
        for j, st in enumerate(steps_raw):
            say = (st.get("say") or "").strip()
            if not say:
                raise StoryboardError(f"{where}.steps[{j}]: say (narration) required")
            latex = st.get("latex")
            if latex is not None and "$" in latex:
                raise StoryboardError(f"{where}.steps[{j}]: latex must not contain $ delimiters")
            if template == "formula_steps" and not latex:
                raise StoryboardError(f"{where}.steps[{j}]: formula_steps requires latex")
            steps.append(Step(say=say, latex=latex, text=st.get("text")))
        if route == "manim":
            params = validate_manim_params(template, s.get("params"),
                                           f"{where} ({scene_id})")
        elif s.get("params"):
            raise StoryboardError(
                f"{where} ({scene_id}): params only allowed for manim route")
        else:
            params = {}
        shot = s.get("shot")
        if shot is not None and (template!="narrative" or not isinstance(shot,str)
                                 or not re.fullmatch(r"[0-9a-f]{32}-\d{2}",shot)):
            raise StoryboardError("无效素材编号")
        if template == "narrative" and (len(steps)!=1 or len(steps[0].say)>150 or len(s["title"])>36):
            raise StoryboardError("讲稿卡每幕一句，最多 150 字，标题最多 36 字")
        scenes.append(Scene(shot=shot, scene_id=scene_id, route=route, template=template,
                            title=s["title"], steps=steps, subtitle=s.get("subtitle"),
                            kicker=s.get("kicker"), params=params))
    if raw.get("aspect") is not None:
        width, height = aspect_dimensions(str(raw["aspect"]))
    else:
        width = int(raw.get("width", 1920))
        height = int(raw.get("height", 1080))
    if (not all(2 <= n <= 4096 and n % 2 == 0 for n in (width, height))
            or not 1 <= int(raw.get("fps", 30)) <= 60):
        raise StoryboardError("Invalid frame dimensions or fps")
    return Storyboard(title=raw.get("title", ""), scenes=scenes,
                      width=width, height=height,
                      fps=int(raw.get("fps", 30)))
