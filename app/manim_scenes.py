"""Manim scenes (route A). Run with .venv-manim python:
  python -m manim render app/manim_scenes.py ParabolaScene ...
Config (duration/title) comes from EDUVIDEO_SCENE_CONFIG JSON file.
Chinese labels use Text; MathTex is not used (no LaTeX suite).
"""
import json
import os

from manim import (Axes, Create, Dot, FadeIn, Scene, Text, Write,
                   BLUE, DOWN, LEFT, RIGHT, UP, WHITE, YELLOW)


def _config() -> dict:
    path = os.environ.get("EDUVIDEO_SCENE_CONFIG")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


class ParabolaScene(Scene):
    """y = x^2 - 2x - 3, roots x=-1 and x=3, vertex (1,-4)."""

    def construct(self):
        cfg = _config()
        duration = float(cfg.get("duration", 12.0))
        title_text = cfg.get("title", "抛物线与方程的根")
        self.camera.background_color = "#0f1b2d"

        title = Text(title_text, font="Microsoft YaHei", font_size=40, color=WHITE)
        title.to_edge(UP, buff=0.35).shift(LEFT * 3.6)
        axes = Axes(
            x_range=[-2.5, 4.5, 1], y_range=[-5, 5, 1],
            x_length=10.6, y_length=5.1,
            axis_config={"color": "#8fa6bf", "include_tip": True},
            # No automatic axis numbers: they use MathTex (needs LaTeX).
            # Tick labels below are plain Text instead.
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
         ).shift(DOWN * 0.05)
        tick_labels = []
        for v in (-1, 0, 1, 2, 3):
            lab = Text(str(v), font="Microsoft YaHei", font_size=26, color="#8fa6bf")
            lab.next_to(axes.c2p(v, 0), DOWN, buff=0.14)
            tick_labels.append(lab)
        for v in (-4, -2, 2, 4):
            lab = Text(str(v), font="Microsoft YaHei", font_size=26, color="#8fa6bf")
            lab.next_to(axes.c2p(0, v), LEFT, buff=0.16)
            tick_labels.append(lab)
        curve = axes.plot(lambda x: x * x - 2 * x - 3, x_range=[-1.9, 3.9], color=BLUE)
        curve.set_stroke(width=7)
        eq = Text("y = x² - 2x - 3", font="Microsoft YaHei", font_size=40, color=YELLOW)
        eq.to_edge(UP, buff=0.42).shift(RIGHT * 4.6)

        root_l = Dot(axes.c2p(-1, 0), color=YELLOW, radius=0.11)
        root_r = Dot(axes.c2p(3, 0), color=YELLOW, radius=0.11)
        lab_l = Text("x = -1", font="Microsoft YaHei", font_size=34, color=YELLOW)
        lab_l.next_to(root_l, UP, buff=0.2).shift(LEFT * 0.35)
        lab_r = Text("x = 3", font="Microsoft YaHei", font_size=34, color=YELLOW)
        lab_r.next_to(root_r, UP, buff=0.2).shift(RIGHT * 0.35)
        vertex = Dot(axes.c2p(1, -4), color=WHITE, radius=0.09)
        lab_v = Text("顶点 (1, -4)", font="Microsoft YaHei", font_size=32, color=WHITE)
        lab_v.next_to(vertex, RIGHT, buff=0.25).shift(UP * 0.32)

        # Animation budget proportional to narration duration; rest is hold.
        t_title = duration * 0.10
        t_axes = duration * 0.18
        t_curve = duration * 0.30
        t_marks = duration * 0.22
        hold = max(0.5, duration - t_title - t_axes - t_curve - t_marks)
        self.play(FadeIn(title), run_time=t_title)
        self.play(Create(axes), *[FadeIn(l) for l in tick_labels], run_time=t_axes)
        self.play(Create(curve), Write(eq), run_time=t_curve)
        self.play(FadeIn(root_l), FadeIn(root_r), FadeIn(lab_l), FadeIn(lab_r),
                  FadeIn(vertex), FadeIn(lab_v), run_time=t_marks)
        self.wait(hold)
