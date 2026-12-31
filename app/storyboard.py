"""Storyboard loading and validation.

Schema follows docs/rendering-design.md section 5:
scene: {scene_id, route: html|manim, template, title, steps[]}
step:  {latex?, text?, say}  -- latex has no $ delimiters, say is narration.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ROUTES = {"html", "manim"}
HTML_TEMPLATES = {"title", "formula_steps", "conclusion"}
MANIM_TEMPLATES = {"parabola", "vt_graph"}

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
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise StoryboardError(f"{where}: param {key} must be a number")
            value = float(value)
            if not (lo <= value <= hi):
                raise StoryboardError(
                    f"{where}: param {key}={value} out of range [{lo}, {hi}]")
            cleaned[key] = value
    merged = {k: spec[1] for k, spec in specs.items()} | cleaned
    if template == "parabola" and merged["a"] == 0:
        raise StoryboardError(f"{where}: param a must be non-zero for parabola")
    if template == "vt_graph" and merged["v"] == merged["v0"]:
        raise StoryboardError(f"{where}: params v and v0 must differ for vt_graph")
    return cleaned


def resolved_params(scene: "Scene") -> dict:
    """Template defaults merged with the scene's validated params."""
    specs = MANIM_PARAM_SPECS.get(scene.template, {})
    return {k: spec[1] for k, spec in specs.items()} | dict(scene.params)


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
        if not scene_id or scene_id in seen_ids:
            raise StoryboardError(f"{where}: scene_id missing or duplicated: {scene_id!r}")
        seen_ids.add(scene_id)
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
        scenes.append(Scene(scene_id=scene_id, route=route, template=template,
                            title=s["title"], steps=steps, subtitle=s.get("subtitle"),
                            kicker=s.get("kicker"), params=params))
    if raw.get("aspect") is not None:
        width, height = aspect_dimensions(str(raw["aspect"]))
    else:
        width = int(raw.get("width", 1920))
        height = int(raw.get("height", 1080))
    return Storyboard(title=raw.get("title", ""), scenes=scenes,
                      width=width, height=height,
                      fps=int(raw.get("fps", 30)))
