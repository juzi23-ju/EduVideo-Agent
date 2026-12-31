"""Manim scenes (route A). Run with .venv-manim python:
  python -m manim render app/manim_scenes.py ParabolaScene ...
Config (duration/title/params/width/height) comes from
EDUVIDEO_SCENE_CONFIG JSON file. Params are validated storyboard
params merged with template defaults (app/storyboard.py).
Chinese labels use Text; MathTex is not used (no LaTeX suite).
"""
import json
import math
import os

from manim import (Axes, Create, Dot, FadeIn, Scene, Text, Write,
                   BLUE, DOWN, LEFT, RIGHT, UP, WHITE, YELLOW)


def _config() -> dict:
    path = os.environ.get("EDUVIDEO_SCENE_CONFIG")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def _layout(cfg: dict) -> dict:
    """Canvas-aware layout: portrait 9:16 gets a narrower, taller axes box
    and stacked title/equation instead of side-by-side."""
    portrait = int(cfg.get("height", 1080)) > int(cfg.get("width", 1920))
    if portrait:
        return {"portrait": True, "x_length": 6.4, "y_length": 7.6,
                "title_shift": 0.0, "eq_shift": 0.0, "font": 34}
    return {"portrait": False, "x_length": 10.6, "y_length": 5.1,
            "title_shift": 3.6, "eq_shift": 4.6, "font": 40}


class ParabolaScene(Scene):
    """y = a*x^2 + b*x + c (params a/b/c; defaults 1/-2/-3 reproduce
    y = x^2 - 2x - 3, roots x=-1 and x=3, vertex (1,-4))."""

    def construct(self):
        cfg = _config()
        params = cfg.get("params") or {}
        a = float(params.get("a", 1.0))
        b = float(params.get("b", -2.0))
        c = float(params.get("c", -3.0))
        show_roots = params.get("show_roots", True)
        show_vertex = params.get("show_vertex", True)
        show_equation = params.get("show_equation", True)
        show_ticks = params.get("show_ticks", True)
        duration = float(cfg.get("duration", 12.0))
        title_text = cfg.get("title", "抛物线与方程的根")
        layout = _layout(cfg)
        self.camera.background_color = "#0f1b2d"

        vertex_x = -b / (2 * a)
        vertex_y = a * vertex_x**2 + b * vertex_x + c
        disc = b * b - 4 * a * c
        roots = []
        if disc >= 0:
            sq = math.sqrt(disc)
            roots = sorted({(-b - sq) / (2 * a), (-b + sq) / (2 * a)})
        # Axis ranges from roots/vertex with padding, defaults match demo.
        xs = [vertex_x, 0.0] + roots
        x_lo, x_hi = min(xs) - 1.5, max(xs) + 1.5
        y_lo = min(vertex_y, 0.0) - 1.0
        y_hi = max(vertex_y, 0.0) + 5.0 if a > 0 else max(vertex_y, 0.0) + 1.0
        if a < 0:
            y_lo = min(vertex_y, 0.0) - 5.0

        title = Text(title_text, font="Microsoft YaHei",
                     font_size=layout["font"], color=WHITE)
        title.to_edge(UP, buff=0.35).shift(LEFT * layout["title_shift"])
        axes = Axes(
            x_range=[x_lo, x_hi, 1], y_range=[y_lo, y_hi, 1],
            x_length=layout["x_length"], y_length=layout["y_length"],
            axis_config={"color": "#8fa6bf", "include_tip": True},
            # No automatic axis numbers: they use MathTex (needs LaTeX).
            # Tick labels below are plain Text instead.
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
         ).shift(DOWN * 0.05)
        tick_labels = []
        if show_ticks:
            for v in range(math.ceil(x_lo), math.floor(x_hi) + 1):
                lab = Text(str(v), font="Microsoft YaHei", font_size=26, color="#8fa6bf")
                lab.next_to(axes.c2p(v, 0), DOWN, buff=0.14)
                tick_labels.append(lab)
            for v in range(math.ceil(y_lo), math.floor(y_hi) + 1):
                if v == 0:
                    continue
                lab = Text(str(v), font="Microsoft YaHei", font_size=26, color="#8fa6bf")
                lab.next_to(axes.c2p(0, v), LEFT, buff=0.16)
                tick_labels.append(lab)
        curve = axes.plot(lambda x: a * x * x + b * x + c,
                          x_range=[x_lo + 0.6, x_hi - 0.6], color=BLUE)
        curve.set_stroke(width=7)

        def _term(coef, var):
            if coef == 0:
                return ""
            sign = "+" if coef > 0 else "-"
            mag = "" if abs(coef) == 1 and var else _fmt(abs(coef))
            return f" {sign} {mag}{var}"

        eq_text = "y = " + (_fmt(a) if a != 1 else "") + "x²" \
            + _term(b, "x") + _term(c, "")
        eq = Text(eq_text, font="Microsoft YaHei",
                  font_size=layout["font"], color=YELLOW)
        if layout["portrait"]:
            eq.next_to(title, DOWN, buff=0.3)
        else:
            eq.to_edge(UP, buff=0.42).shift(RIGHT * layout["eq_shift"])

        marks = []
        if show_roots:
            for r in roots:
                dot = Dot(axes.c2p(r, 0), color=YELLOW, radius=0.11)
                lab = Text(f"x = {_fmt(r)}", font="Microsoft YaHei",
                           font_size=34, color=YELLOW)
                lab.next_to(dot, UP, buff=0.2)
                marks += [dot, lab]
        if show_vertex:
            vertex = Dot(axes.c2p(vertex_x, vertex_y), color=WHITE, radius=0.09)
            lab_v = Text(f"顶点 ({_fmt(vertex_x)}, {_fmt(vertex_y)})",
                         font="Microsoft YaHei", font_size=32, color=WHITE)
            lab_v.next_to(vertex, RIGHT, buff=0.25).shift(UP * 0.32)
            marks += [vertex, lab_v]

        # Animation budget proportional to narration duration; rest is hold.
        t_title = duration * 0.10
        t_axes = duration * 0.18
        t_curve = duration * 0.30
        t_marks = duration * 0.22
        hold = max(0.5, duration - t_title - t_axes - t_curve - t_marks)
        self.play(FadeIn(title), run_time=t_title)
        self.play(Create(axes), *[FadeIn(l) for l in tick_labels], run_time=t_axes)
        curve_anims = [Create(curve)] + ([Write(eq)] if show_equation else [])
        self.play(*curve_anims, run_time=t_curve)
        if marks:
            self.play(*[FadeIn(m) for m in marks], run_time=t_marks)
        else:
            self.wait(t_marks)
        self.wait(hold)


class VtGraphScene(Scene):
    """v-t graph for uniform acceleration: v = v0 + a*t.

    The trapezoid under the line (parallel sides v0 and v, width t)
    is shaded as rectangle + triangle; its area equals displacement.
    Params v0/v/t (defaults 1.5/4.5/4 reproduce the physics demo).
    """

    def construct(self):
        from manim import DashedLine, Polygon

        cfg = _config()
        duration = float(cfg.get("duration", 15.0))
        title_text = cfg.get("title", "v-t 图像与梯形面积")
        params = cfg.get("params") or {}
        v0 = float(params.get("v0", 1.5))
        v_end = float(params.get("v", 4.5))
        t_end = float(params.get("t", 4.0))
        show_labels = params.get("show_labels", True)
        show_area_label = params.get("show_area_label", True)
        show_equation = params.get("show_equation", True)
        show_shading = params.get("show_shading", True)
        layout = _layout(cfg)
        self.camera.background_color = "#0f1b2d"
        x_max = t_end * 1.25
        y_max = max(v0, v_end) * 1.22

        title = Text(title_text, font="Microsoft YaHei",
                     font_size=layout["font"], color=WHITE)
        title.to_edge(UP, buff=0.35).shift(LEFT * (0 if layout["portrait"] else 2.5))
        axes = Axes(
            x_range=[0, x_max, 1], y_range=[0, y_max, 1],
            x_length=layout["x_length"],
            y_length=layout["y_length"] if layout["portrait"] else 4.7,
            axis_config={"color": "#8fa6bf", "include_tip": True},
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
        ).shift(LEFT * 0.4 + UP * 0.45)
        axis_labels = []
        lab_v_axis = Text("v", font="Microsoft YaHei", font_size=36, color="#8fa6bf")
        lab_v_axis.next_to(axes.c2p(0, y_max), UP, buff=0.12)
        lab_t_axis = Text("t", font="Microsoft YaHei", font_size=36, color="#8fa6bf")
        lab_t_axis.next_to(axes.c2p(x_max, 0), RIGHT, buff=0.14)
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
        eq = Text("v = v₀ + at", font="Microsoft YaHei",
                  font_size=layout["font"], color=YELLOW)
        if layout["portrait"]:
            eq.next_to(title, DOWN, buff=0.3)
        else:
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
        lab_area.move_to(axes.c2p(t_end * 0.48, v0 * 0.7))
        marks += [dot_v0, dot_v]
        if show_labels:
            marks += [lab_v0, lab_v, lab_t]
        if show_area_label:
            marks.append(lab_area)

        t_title = duration * 0.08
        t_axes = duration * 0.16
        t_line = duration * 0.26
        t_shade = duration * 0.22
        t_marks = duration * 0.14
        hold = max(0.5, duration - t_title - t_axes - t_line - t_shade - t_marks)
        self.play(FadeIn(title), run_time=t_title)
        self.play(Create(axes), *[FadeIn(l) for l in axis_labels], run_time=t_axes)
        line_anims = [Create(line)] + ([Write(eq)] if show_equation else [])
        self.play(*line_anims, run_time=t_line)
        if show_shading:
            self.play(FadeIn(rect), FadeIn(tri), Create(split), run_time=t_shade)
        else:
            self.wait(t_shade)
        self.play(*[FadeIn(m) for m in marks], run_time=t_marks)
        self.wait(hold)
