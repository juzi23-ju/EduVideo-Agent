"""Invoke Manim in its isolated .venv-manim environment."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from .presets import palette
from .storyboard import Scene, resolved_params

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_SCENES = {"parabola_sweep": "ParabolaSweepScene", "parabola": "ParabolaScene", "vt_graph": "VtGraphScene",
                   "function_graph": "FunctionGraphScene",
                   "geometry_triangle": "GeometryTriangleScene",
                   "geometry_circle": "GeometryCircleScene",
                   "geometry_ellipse": "GeometryEllipseScene"}


def render_manim_scene(scene: Scene, duration: float, work_dir: Path,
                       width: int = 1920, height: int = 1080, fps: int = 30, preset="classic") -> Path:
    manim_python = os.environ.get("MANIM_PYTHON") or str(
        ROOT / ".venv-manim" / "Scripts" / "python.exe")
    work_dir.mkdir(parents=True, exist_ok=True)
    config = work_dir / f"{scene.scene_id}_config.json"
    config.write_text(json.dumps(
        {"duration": duration, "title": scene.title,
         "params": resolved_params(scene), "palette": palette(preset) if preset != "classic" else {},
         "width": width, "height": height}, ensure_ascii=False), encoding="utf-8")
    media_dir = work_dir / "manim-media"
    env = dict(os.environ, EDUVIDEO_SCENE_CONFIG=str(config))
    for key in ("EDU_ACCESS_TOKEN","BAILIAN_API_KEY","DASHSCOPE_API_KEY","LLM_API_KEY"):
        env.pop(key,None)
    cmd = [manim_python, "-m", "manim", "render",
           "--resolution", f"{width},{height}", "--fps", str(fps),
           "--format", "mp4", "--media_dir", str(media_dir),
           "--output_file", scene.scene_id,
           str(ROOT / "app" / "manim_scenes.py"), TEMPLATE_SCENES[scene.template]]
    log = work_dir / f"{scene.scene_id}_manim.log"
    with open(log, "w", encoding="utf-8") as f:
        result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"manim failed for {scene.scene_id}, see {log}")
    candidates = sorted(media_dir.rglob(f"{scene.scene_id}.mp4"))
    if not candidates:
        raise RuntimeError(f"manim output not found for {scene.scene_id}, see {log}")
    return candidates[-1]
