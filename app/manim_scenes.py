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


class VtGraphScene(Scene):
    """v-t graph for uniform acceleration: v = v0 + a*t.

    The trapezoid under the line (parallel sides v0 and v, width t)
    is shaded as rectangle + triangle; its area equals displacement.
    Numeric example: v0=1.5, v=4.5 at t=4 (a=0.75 in graph units).
    """

    def construct(self):
        from manim import DashedLine, Polygon

        cfg = _config()
        duration = float(cfg.get("duration", 15.0))
        title_text = cfg.get("title", "v-t 图像与梯形面积")
        self.camera.background_color = "#0f1b2d"
        v0, v_end, t_end = 1.5, 4.5, 4.0

        title = Text(title_text, font="Microsoft YaHei", font_size=40, color=WHITE)
        title.to_edge(UP, buff=0.35).shift(LEFT * 2.5)
        axes = Axes(
            x_range=[0, 5, 1], y_range=[0, 5.5, 1],
            x_length=10.6, y_length=4.7,
            axis_config={"color": "#8fa6bf", "include_tip": True},
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
        ).shift(LEFT * 0.4 + UP * 0.45)
        axis_labels = []
        lab_v_axis = Text("v", font="Microsoft YaHei", font_size=36, color="#8fa6bf")
        lab_v_axis.next_to(axes.c2p(0, 5.5), UP, buff=0.12)
        lab_t_axis = Text("t", font="Microsoft YaHei", font_size=36, color="#8fa6bf")
        lab_t_axis.next_to(axes.c2p(5, 0), RIGHT, buff=0.14)
        axis_labels += [lab_v_axis, lab_t_axis]

        # Trapezoid split: rectangle (0..v0) + triangle (v0..v).
        rect = Polygon(
            axes.c2p(0, 0), axes.c2p(t_end, 0),
            axes.c2p(t_end, v0), axes.c2p(0, v0),
            color="#2e86ab", fill_opacity=0.45, stroke_width=0)
        tri = Polygon(
            axes.c2p(0, v0), axes.c2p(t_end, v0), axes.c2p(t_end, v_end),
            color="#f5b942", fill_opacity=0.45, stroke_width=0)
        split = DashedLine(axes.c2p(0, v0), axes.c2p(t_end, v0),
                           color=WHITE, stroke_width=3)
        line = axes.plot(lambda t: v0 + (v_end - v0) / t_end * t,
                         x_range=[0, t_end], color=YELLOW)
        line.set_stroke(width=7)
        eq = Text("v = v₀ + at", font="Microsoft YaHei", font_size=40, color=YELLOW)
        eq.to_edge(UP, buff=0.42).shift(RIGHT * 4.4)

        marks = []
        lab_v0 = Text("v₀", font="Microsoft YaHei", font_size=38, color=WHITE)
        lab_v0.next_to(axes.c2p(0, v0), LEFT, buff=0.22)
        lab_v = Text("v", font="Microsoft YaHei", font_size=38, color=YELLOW)
        lab_v.next_to(axes.c2p(t_end, v_end), RIGHT, buff=0.22)
        lab_t = Text("t", font="Microsoft YaHei", font_size=38, color=WHITE)
        lab_t.next_to(axes.c2p(t_end, 0), DOWN, buff=0.18)
        dot_v0 = Dot(axes.c2p(0, v0), color=WHITE, radius=0.09)
        dot_v = Dot(axes.c2p(t_end, v_end), color=YELLOW, radius=0.11)
        lab_area = Text("面积 S = 位移 x", font="Microsoft YaHei",
                        font_size=38, color=WHITE)
        lab_area.move_to(axes.c2p(1.9, 1.05))
        marks += [lab_v0, lab_v, lab_t, dot_v0, dot_v, lab_area]

        t_title = duration * 0.08
        t_axes = duration * 0.16
        t_line = duration * 0.26
        t_shade = duration * 0.22
        t_marks = duration * 0.14
        hold = max(0.5, duration - t_title - t_axes - t_line - t_shade - t_marks)
        self.play(FadeIn(title), run_time=t_title)
        self.play(Create(axes), *[FadeIn(l) for l in axis_labels], run_time=t_axes)
        self.play(Create(line), Write(eq), run_time=t_line)
        self.play(FadeIn(rect), FadeIn(tri), Create(split), run_time=t_shade)
        self.play(*[FadeIn(m) for m in marks], run_time=t_marks)
        self.wait(hold)
