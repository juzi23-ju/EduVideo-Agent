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
        scenes.append(Scene(scene_id=scene_id, route=route, template=template,
                            title=s["title"], steps=steps, subtitle=s.get("subtitle"),
                            kicker=s.get("kicker")))
    return Storyboard(title=raw.get("title", ""), scenes=scenes,
                      width=int(raw.get("width", 1920)), height=int(raw.get("height", 1080)),
                      fps=int(raw.get("fps", 30)))
