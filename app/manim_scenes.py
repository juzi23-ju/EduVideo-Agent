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


_colors = _config().get("palette", {})
BACKGROUND = _colors.get("bg", "#0f1b2d")
MUTED = _colors.get("muted", "#8fa6bf")
AREA = _colors.get("curve", "#2e86ab")
HIGHLIGHT = _colors.get("accent", "#f5b942")
WHITE = _colors.get("ink", WHITE)
BLUE = _colors.get("curve", BLUE)
YELLOW = _colors.get("accent", YELLOW)


def _tick_step(lo, hi, capacity):
    raw = (hi-lo)/capacity
    unit = 10**math.floor(math.log10(raw))
    return next(m*unit for m in (1, 2, 2.5, 5, 10) if m*unit >= raw)


def _legible(label):
    label.add_background_rectangle(color=BACKGROUND, opacity=.94, buff=.025)
    label.set_z_index(5)
    return label


def _numbers(axes, xr, yr, size, *, skip_x=(), skip_y=()):
    labels = []
    x0, y0 = min(max(0, xr[0]), xr[1]), min(max(0, yr[0]), yr[1])
    for horizontal, (lo, hi, delta), omit in ((True, xr, skip_x), (False, yr, skip_y)):
        for i in range(math.ceil(lo/delta), math.floor(hi/delta)+1):
            value = i*delta
            if not i or hi-value < delta*.56 or any(abs(value-t) < delta*.55 for t in omit):
                continue
            lab = Text(_fmt(value), font="Microsoft YaHei", font_size=size, color=MUTED)
            anchor = axes.c2p(value, y0) if horizontal else axes.c2p(x0, value)
            lab.next_to(anchor, DOWN if horizontal else LEFT, buff=.12)
            labels.append(_legible(lab))
    if x0 == y0 == 0:
        zero = Text("0", font="Microsoft YaHei", font_size=size, color=MUTED)
        zero.next_to(axes.c2p(0,0), DOWN+LEFT, buff=.1)
        labels.append(_legible(zero))
    return labels


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def _layout(cfg: dict) -> dict:
    """Canvas-aware layout: portrait 9:16 gets a narrower, taller axes box
    and stacked title/equation instead of side-by-side."""
    portrait = int(cfg.get("height", 1080)) > int(cfg.get("width", 1920))
    if portrait:
        return {"portrait": True, "x_length": 3.9, "y_length": 5.0,
                "title_shift": 0.0, "eq_shift": 0.0, "font": 28}
    return {"portrait": False, "x_length": 10.6, "y_length": 5.1,
            "title_shift": 3.6, "eq_shift": 4.6, "font": 40}


def _apply_frame(scene, cfg: dict) -> None:
    """Match the camera frame to the canvas aspect.

    Manim's --resolution only sets pixel size; the default frame stays
    14.22x8 (16:9), so a 1080x1920 render letterboxes the landscape
    frame into the middle of the portrait canvas. Setting the camera
    frame to 4.5x8 for portrait makes layouts fill the canvas.
    """
    width = int(cfg.get("width", 1920))
    height = int(cfg.get("height", 1080))
    if height > width:
        scene.camera.frame_width = 8.0 * width / height
        scene.camera.frame_height = 8.0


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
        _apply_frame(self, cfg)
        self.camera.background_color = BACKGROUND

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
        xr = [x_lo, x_hi, _tick_step(x_lo, x_hi, 7 if layout["portrait"] else 15)]
        yr = [y_lo, y_hi, _tick_step(y_lo, y_hi, 8)]
        axes = Axes(
            x_range=xr, y_range=yr,
            x_length=layout["x_length"], y_length=layout["y_length"],
            axis_config={"color": MUTED, "include_tip": True},
            # No automatic axis numbers: they use MathTex (needs LaTeX).
            # Tick labels below are plain Text instead.
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
         ).shift(DOWN * 0.05)
        tick_labels = _numbers(axes, xr, yr, 17 if layout["portrait"] else 23,
                               skip_x=roots if show_roots else ()) if show_ticks else []
        for name, point, direction in (("x", axes.c2p(x_hi, 0), RIGHT),
                                        ("y", axes.c2p(0, y_hi), UP)):
            tick_labels.append(Text(name, font="Microsoft YaHei", font_size=25,
                                    color=MUTED).next_to(point, direction, buff=.1))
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
                marks += [dot, _legible(lab)]
        if show_vertex:
            vertex = Dot(axes.c2p(vertex_x, vertex_y), color=WHITE, radius=0.09)
            lab_v = Text(f"顶点 ({_fmt(vertex_x)}, {_fmt(vertex_y)})",
                         font="Microsoft YaHei", font_size=32, color=WHITE)
            lab_v.next_to(vertex, RIGHT, buff=0.25).shift(UP * 0.32)
            marks += [vertex, _legible(lab_v)]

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
        _apply_frame(self, cfg)
        self.camera.background_color = BACKGROUND
        x_max = t_end * 1.25
        y_max = max(v0, v_end) * 1.22

        title = Text(title_text, font="Microsoft YaHei",
                     font_size=layout["font"], color=WHITE)
        title.to_edge(UP, buff=0.35).shift(LEFT * (0 if layout["portrait"] else 2.5))
        xr = [0, x_max, _tick_step(0, x_max, 7 if layout["portrait"] else 15)]
        yr = [0, y_max, _tick_step(0, y_max, 8)]
        axes = Axes(
            x_range=xr, y_range=yr,
            x_length=layout["x_length"],
            y_length=layout["y_length"] if layout["portrait"] else 4.7,
            axis_config={"color": MUTED, "include_tip": True},
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
        ).shift(LEFT * 0.4 + UP * 0.45)
        axis_labels = _numbers(axes, xr, yr, 17 if layout["portrait"] else 23,
                               skip_y=(v0,) if show_labels else (),
                               skip_x=(t_end,) if show_labels else ())
        lab_v_axis = Text("v", font="Microsoft YaHei", font_size=36, color=MUTED)
        lab_v_axis.next_to(axes.c2p(0, y_max), UP, buff=0.12)
        lab_t_axis = Text("t", font="Microsoft YaHei", font_size=36, color=MUTED)
        lab_t_axis.next_to(axes.c2p(x_max, 0), RIGHT, buff=0.14)
        axis_labels += [lab_v_axis, lab_t_axis]

        # Trapezoid split: rectangle (0..v0) + triangle (v0..v).
        rect = Polygon(
            axes.c2p(0, 0), axes.c2p(t_end, 0),
            axes.c2p(t_end, v0), axes.c2p(0, v0),
            color=AREA, fill_opacity=0.45, stroke_width=0)
        tri = Polygon(
            axes.c2p(0, v0), axes.c2p(t_end, v0), axes.c2p(t_end, v_end),
            color=HIGHLIGHT, fill_opacity=0.45, stroke_width=0)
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
        lab_v0 = Text(f"v₀={_fmt(v0)}", font="Microsoft YaHei", font_size=23, color=WHITE)
        lab_v0.next_to(axes.c2p(0, v0), LEFT, buff=0.22)
        lab_v = Text(f"v={_fmt(v_end)}", font="Microsoft YaHei", font_size=26, color=YELLOW)
        lab_v.next_to(axes.c2p(t_end, v_end), RIGHT, buff=0.22)
        lab_t = Text(f"t={_fmt(t_end)}", font="Microsoft YaHei", font_size=24, color=WHITE)
        lab_t.next_to(axes.c2p(t_end, 0), DOWN, buff=0.18)
        dot_v0 = Dot(axes.c2p(0, v0), color=WHITE, radius=0.09)
        dot_v = Dot(axes.c2p(t_end, v_end), color=YELLOW, radius=0.11)
        lab_area = Text("面积 S = 位移 x", font="Microsoft YaHei",
                        font_size=38, color=WHITE)
        # Keep the caption inside the shaded region even for a zero start speed.
        span = abs(axes.c2p(t_end, 0)[0] - axes.c2p(0, 0)[0])
        if lab_area.width > span * 0.52:
            lab_area.scale_to_fit_width(span * 0.52)
        center = 0.65 if v_end >= v0 else 0.35
        lab_area.move_to(axes.c2p(t_end * center, max(v0, v_end) * 0.25))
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


def _function_label(params: dict) -> str:
    func = params.get("func_type", "sin")
    amp = float(params.get("amplitude", 1.0))
    freq = float(params.get("frequency", 1.0))
    phase = float(params.get("phase", 0.0))
    offset = float(params.get("offset", 0.0))
    if func == "poly":
        coeffs = params.get("coeffs") or [0.0, 0.0, 1.0]
        terms = []
        for i, c in enumerate(coeffs):
            if c == 0:
                continue
            var = "" if i == 0 else ("x" if i == 1 else f"x^{i}")
            terms.append(f"{_fmt(c)}{var}" if abs(c) != 1 or not var
                         else ("-" if c < 0 else "") + var)
        body = " + ".join(terms).replace("+ -", "- ") or "0"
        return f"y = {body}"
    inner = "x" if freq == 1 else f"{_fmt(freq)}x"
    if phase:
        inner += f" {'+' if phase > 0 else '-'} {_fmt(abs(phase))}"
    amp_text = "" if amp == 1 else ("-" if amp == -1 else _fmt(amp))
    label = f"y = {amp_text}{func}({inner})"
    if offset:
        label += f" {'+' if offset > 0 else '-'} {_fmt(abs(offset))}"
    return label


class FunctionGraphScene(Scene):
    """Whitelist function graph (batch4): sin/cos/tan/exp/log/sqrt/poly.

    Expression comes only from validated params (app/storyboard.py
    evaluate_function); no arbitrary code execution. Out-of-domain
    samples break the curve into segments.
    """

    def construct(self):
        from manim import VMobject

        # Import here: manim_scenes runs under .venv-manim, storyboard
        # is pure stdlib so importing it is safe.
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        from app.storyboard import evaluate_function

        cfg = _config()
        params = cfg.get("params") or {}
        duration = float(cfg.get("duration", 12.0))
        title_text = cfg.get("title", "函数图像")
        layout = _layout(cfg)
        _apply_frame(self, cfg)
        self.camera.background_color = BACKGROUND
        x_min = float(params.get("x_min", -6.2832))
        x_max = float(params.get("x_max", 6.2832))
        show_labels = params.get("show_labels", True)
        show_equation = params.get("show_equation", True)
        show_ticks = params.get("show_ticks", True)

        samples = []
        n = 400
        for i in range(n + 1):
            x = x_min + (x_max - x_min) * i / n
            samples.append((x, evaluate_function(params, x)))
        finite = [y for _, y in samples if math.isfinite(y)]
        y_lo = min(min(finite, default=-1.0), 0.0)
        y_hi = max(max(finite, default=1.0), 0.0)
        # Clip extreme ranges (tan/exp) so the interesting part shows.
        span = y_hi - y_lo
        if span > 20:
            mid = (y_hi + y_lo) / 2
            y_lo, y_hi = mid - 10, mid + 10
        pad = max(0.5, (y_hi - y_lo) * 0.12)
        y_lo -= pad
        y_hi += pad

        title = Text(title_text, font="Microsoft YaHei",
                     font_size=layout["font"], color=WHITE)
        title.to_edge(UP, buff=0.35).shift(LEFT * layout["title_shift"])
        xr = [x_min, x_max, _tick_step(x_min, x_max, 7 if layout["portrait"] else 15)]
        yr = [y_lo, y_hi, _tick_step(y_lo, y_hi, 8)]
        axes = Axes(
            x_range=xr, y_range=yr,
            x_length=layout["x_length"], y_length=layout["y_length"],
            axis_config={"color": MUTED, "include_tip": True},
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
        ).shift(DOWN * 0.05)
        tick_labels = _numbers(axes, xr, yr, 17 if layout["portrait"] else 23) if show_ticks else []
        # Curve as segments split at non-finite / clipped samples.
        segments, current = [], []
        for x, y in samples:
            if math.isfinite(y) and y_lo <= y <= y_hi:
                current.append(axes.c2p(x, y))
            else:
                if len(current) > 1:
                    segments.append(current)
                current = []
        if len(current) > 1:
            segments.append(current)
        curves = []
        for pts in segments:
            curve = VMobject(color=BLUE)
            curve.set_points_as_corners(pts)
            curve.set_stroke(width=7)
            curves.append(curve)
        eq = Text(_function_label(params), font="Microsoft YaHei",
                  font_size=layout["font"], color=YELLOW)
        if layout["portrait"]:
            eq.next_to(title, DOWN, buff=0.3)
        else:
            eq.to_edge(UP, buff=0.42).shift(RIGHT * layout["eq_shift"])
        marks = []
        if show_labels:
            lab_x = Text("x", font="Microsoft YaHei", font_size=34,
                         color=MUTED)
            lab_x.next_to(axes.c2p(x_max, 0), RIGHT, buff=0.14)
            lab_y = Text("y", font="Microsoft YaHei", font_size=34,
                         color=MUTED)
            lab_y.next_to(axes.c2p(0, y_hi), UP, buff=0.12)
            marks += [lab_x, lab_y]

        t_title = duration * 0.10
        t_axes = duration * 0.18
        t_curve = duration * 0.32
        t_marks = duration * 0.15
        hold = max(0.5, duration - t_title - t_axes - t_curve - t_marks)
        self.play(FadeIn(title), run_time=t_title)
        self.play(Create(axes), *[FadeIn(l) for l in tick_labels],
                  run_time=t_axes)
        curve_anims = [Create(c) for c in curves]
        if show_equation:
            curve_anims.append(Write(eq))
        if curve_anims:
            self.play(*curve_anims, run_time=t_curve)
        else:
            self.wait(t_curve)
        if marks:
            self.play(*[FadeIn(m) for m in marks], run_time=t_marks)
        else:
            self.wait(t_marks)
        self.wait(hold)


class GeometryTriangleScene(Scene):
    """Triangle with vertex/side/angle labels (batch4).

    Vertices from params ax/ay/bx/by/cx/cy; right-angle marker drawn
    at any vertex whose angle is ~90 degrees when enabled.
    """

    def construct(self):
        from manim import Line, Polygon

        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        from app.storyboard import triangle_geometry

        cfg = _config()
        params = cfg.get("params") or {}
        duration = float(cfg.get("duration", 12.0))
        title_text = cfg.get("title", "三角形")
        layout = _layout(cfg)
        _apply_frame(self, cfg)
        self.camera.background_color = BACKGROUND
        geo = triangle_geometry(params)
        pts = geo["points"]
        show_labels = params.get("show_labels", True)
        show_sides = params.get("show_sides", True)
        show_angles = params.get("show_angles", True)
        show_right = params.get("show_right_angle", True)

        # Scale/translate math coords into the canvas box.
        xs = [p[0] for p in pts.values()]
        ys = [p[1] for p in pts.values()]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        w = max(max(xs) - min(xs), 1e-6)
        h = max(max(ys) - min(ys), 1e-6)
        box_w = 3.8 if layout["portrait"] else 9.0
        box_h = 5.2 if layout["portrait"] else 4.6
        scale = min(box_w / w, box_h / h)

        def to_screen(p):
            return [(p[0] - cx) * scale, (p[1] - cy) * scale + (0.2 if layout["portrait"] else 0.45), 0]

        screen = {k: to_screen(p) for k, p in pts.items()}
        title = Text(title_text, font="Microsoft YaHei",
                     font_size=layout["font"], color=WHITE)
        title.to_edge(UP, buff=0.35)
        tri = Polygon(screen["A"], screen["B"], screen["C"],
                      color=BLUE, fill_opacity=0.18, stroke_width=7)

        marks = []
        if show_labels:
            for name in "ABC":
                dot = Dot(screen[name], color=YELLOW, radius=0.09)
                lab = Text(name, font="Microsoft YaHei", font_size=38,
                           color=WHITE)
                # Push label away from centroid.
                gx = sum(p[0] for p in screen.values()) / 3
                gy = sum(p[1] for p in screen.values()) / 3
                dx, dy = screen[name][0] - gx, screen[name][1] - gy
                norm = math.hypot(dx, dy) or 1.0
                lab.move_to([screen[name][0] + dx / norm * 0.45,
                             screen[name][1] + dy / norm * 0.45, 0])
                marks += [dot, _legible(lab)]
        if show_sides:
            for side, (p, q) in {"AB": ("A", "B"), "BC": ("B", "C"),
                                 "CA": ("C", "A")}.items():
                mid = [(screen[p][0] + screen[q][0]) / 2,
                       (screen[p][1] + screen[q][1]) / 2, 0]
                lab = Text(f"{side} = {_fmt(round(geo['sides'][side], 2))}",
                           font="Microsoft YaHei", font_size=32,
                           color=YELLOW)
                # Offset by the projected half-size along the outward normal.
                dx = screen[q][0] - screen[p][0]
                dy = screen[q][1] - screen[p][1]
                length = math.hypot(dx, dy) or 1.0
                nx, ny = -dy / length, dx / length
                other = screen[next(k for k in "ABC" if k not in side)]
                if nx * (other[0] - mid[0]) + ny * (other[1] - mid[1]) > 0:
                    nx, ny = -nx, -ny
                gap = (abs(nx) * lab.width + abs(ny) * lab.height) / 2 + 0.12
                lab.move_to([mid[0] + nx * gap, mid[1] + ny * gap, 0])
                marks.append(lab)
        if show_angles:
            for name in "ABC":
                ang = geo["angles"][name]
                lab = Text(f"∠{name} = {_fmt(round(ang))}°",
                           font="Microsoft YaHei", font_size=23,
                           color=WHITE)
                gx = sum(p[0] for p in screen.values()) / 3
                gy = sum(p[1] for p in screen.values()) / 3
                lab.move_to([screen[name][0]
                             + (gx - screen[name][0]) * 0.53,
                             screen[name][1]
                             + (gy - screen[name][1]) * 0.53, 0])
                marks.append(lab)
        if show_right:
            for name, (p, q) in {"A": ("B", "C"), "B": ("A", "C"),
                                 "C": ("A", "B")}.items():
                if abs(geo["angles"][name] - 90.0) > 1.0:
                    continue
                v = screen[name]
                u1 = [screen[p][i] - v[i] for i in range(2)]
                u2 = [screen[q][i] - v[i] for i in range(2)]
                n1 = math.hypot(*u1) or 1.0
                n2 = math.hypot(*u2) or 1.0
                s = 0.42
                p1 = [v[0] + u1[0] / n1 * s, v[1] + u1[1] / n1 * s, 0]
                p2 = [p1[0] + u2[0] / n2 * s, p1[1] + u2[1] / n2 * s, 0]
                p3 = [v[0] + u2[0] / n2 * s, v[1] + u2[1] / n2 * s, 0]
                marks.append(Line(p1, p2, color=WHITE, stroke_width=4))
                marks.append(Line(p2, p3, color=WHITE, stroke_width=4))

        t_title = duration * 0.10
        t_tri = duration * 0.32
        t_marks = duration * 0.30
        hold = max(0.5, duration - t_title - t_tri - t_marks)
        self.play(FadeIn(title), run_time=t_title)
        self.play(Create(tri), run_time=t_tri)
        if marks:
            self.play(*[FadeIn(m) for m in marks], run_time=t_marks)
        else:
            self.wait(t_marks)
        self.wait(hold)


class GeometryCircleScene(Scene):
    """Circle with centre/radius/equation labels.

    Params center_x/center_y/radius (defaults origin, r=3) plus
    show_center/show_radius/show_equation/show_labels/show_ticks.
    Axes ranges are centred on the circle centre and sized so one
    math unit is the same screen length on both axes (a circle must
    not render as an ellipse). The axes box sits above the burned-in
    subtitle band.
    """

    def construct(self):
        from manim import Circle, Line

        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        from app.storyboard import circle_geometry

        cfg = _config()
        params = cfg.get("params") or {}
        duration = float(cfg.get("duration", 12.0))
        title_text = cfg.get("title", "圆")
        layout = _layout(cfg)
        _apply_frame(self, cfg)
        self.camera.background_color = BACKGROUND
        geo = circle_geometry(params)
        cx, cy = geo["center"]
        radius = geo["radius"]
        show_center = params.get("show_center", True)
        show_radius = params.get("show_radius", True)
        show_equation = params.get("show_equation", True)
        show_labels = params.get("show_labels", True)
        show_ticks = params.get("show_ticks", True)

        if layout["portrait"]:
            x_length, y_length = 3.4, 4.0
            half_y = radius * 1.5
        else:
            x_length, y_length = 10.6, 5.0
            half_y = radius * 1.32
        half_x = half_y * x_length / y_length
        x_lo, x_hi = cx - half_x, cx + half_x
        y_lo, y_hi = cy - half_y, cy + half_y
        title = Text(title_text, font="Microsoft YaHei",
                     font_size=layout["font"], color=WHITE)
        title.to_edge(UP, buff=0.35)
        if not layout["portrait"]:
            title.shift(LEFT * layout["title_shift"])
        xr = [x_lo, x_hi, _tick_step(x_lo, x_hi, 7 if layout["portrait"] else 15)]
        yr = [y_lo, y_hi, _tick_step(y_lo, y_hi, 8)]
        axes = Axes(
            x_range=xr, y_range=yr,
            x_length=x_length, y_length=y_length,
            axis_config={"color": MUTED, "include_tip": True},
            x_axis_config={"include_numbers": False},
            y_axis_config={"include_numbers": False},
        )
        # Lift the plot clear of the subtitle band (landscape) while
        # leaving room for title/equation above it.
        axes.shift(DOWN * 0.12 if layout["portrait"] else UP * 0.28)

        label_font = 22 if layout["portrait"] else 32
        tick_font = 18 if layout["portrait"] else 24
        tick_labels = _numbers(axes, xr, yr, tick_font) if show_ticks else []

        unit = x_length / (x_hi - x_lo)  # screen units per math unit
        circle = Circle(radius=radius * unit, color=BLUE,
                        fill_opacity=0.12, stroke_width=7)
        circle.move_to(axes.c2p(cx, cy))

        eq_font = layout["font"]
        if len(geo["equation"]) > 24:
            eq_font = min(eq_font, 28)
        elif len(geo["equation"]) > 16:
            eq_font = min(eq_font, 34)
        if layout["portrait"]:
            eq_font = min(eq_font, 20 if len(geo["equation"]) > 16 else 24)
        eq = Text(geo["equation"], font="Microsoft YaHei",
                  font_size=eq_font, color=YELLOW)
        if layout["portrait"]:
            eq.next_to(title, DOWN, buff=0.3)
        else:
            # Right-align: a centred long equation ("(x - 3)² + ...")
            # ran off the right edge when shifted by eq_shift.
            eq.to_edge(UP, buff=0.42)
            eq.to_edge(RIGHT, buff=0.5)

        marks = []
        centre_dot = Dot(axes.c2p(cx, cy), color=YELLOW, radius=0.1)
        if show_center:
            lab_c = Text(f"圆心 O({_fmt(cx)}, {_fmt(cy)})",
                         font="Microsoft YaHei", font_size=label_font,
                         color=WHITE)
            if layout["portrait"]:
                lab_c.next_to(eq if show_equation else title, DOWN, buff=.15)
            else:
                lab_c.next_to(circle, RIGHT, buff=.36)
                if lab_c.width > 3.1:
                    lab_c.scale_to_fit_width(3.1)
            lab_c.add_background_rectangle(color=BACKGROUND, opacity=.94, buff=.045)
            lab_c.set_z_index(6)
            marks += [centre_dot, lab_c]
        if show_radius:
            ang = math.radians(45)
            rim = axes.c2p(cx + radius * math.cos(ang),
                           cy + radius * math.sin(ang))
            radius_line = Line(axes.c2p(cx, cy), rim, color=YELLOW,
                               stroke_width=6)
            lab_r = Text(f"半径 r = {_fmt(radius)}",
                         font="Microsoft YaHei", font_size=label_font,
                         color=YELLOW)
            if layout["portrait"]:
                lab_r.next_to(lab_c if show_center else (eq if show_equation else title), DOWN, buff=.12)
            else:
                lab_r.next_to(circle, RIGHT, buff=.36).shift(UP*.92)
            lab_r.add_background_rectangle(color=BACKGROUND, opacity=.94, buff=.045)
            lab_r.set_z_index(6)
            marks += [radius_line, lab_r]
        if show_labels:
            lab_x = Text("x", font="Microsoft YaHei",
                         font_size=label_font, color=MUTED)
            lab_x.next_to(axes.c2p(x_hi, 0) if y_lo <= 0 <= y_hi
                          else axes.c2p(x_hi, y_lo), RIGHT, buff=0.12)
            lab_y = Text("y", font="Microsoft YaHei",
                         font_size=label_font, color=MUTED)
            lab_y.next_to(axes.y_axis.get_end(), LEFT if layout["portrait"] else UP, buff=.19)
            marks += [lab_x, lab_y]

        t_title = duration * 0.10
        t_axes = duration * 0.18
        t_circle = duration * 0.32
        t_marks = duration * 0.20
        hold = max(0.5, duration - t_title - t_axes - t_circle - t_marks)
        self.play(FadeIn(title), run_time=t_title)
        self.play(Create(axes), *[FadeIn(l) for l in tick_labels],
                  run_time=t_axes)
        circle_anims = [Create(circle)]
        if show_equation:
            circle_anims.append(Write(eq))
        self.play(*circle_anims, run_time=t_circle)
        if marks:
            self.play(*[FadeIn(m) for m in marks], run_time=t_marks)
        else:
            self.wait(t_marks)
        self.wait(hold)


class ParabolaSweepScene(Scene):
    """Continuously sample y=a*x² on the visible part of a fixed coordinate plane."""
    def construct(self):
        from manim import ValueTracker, always_redraw, linear
        cfg = _config()
        _apply_frame(self,cfg)
        self.camera.background_color=BACKGROUND
        params=cfg.get("params",{})
        start=float(params.get("start_a",.5))
        end=float(params.get("end_a",2))
        seconds=float(cfg.get("duration",8))
        portrait=_layout(cfg)["portrait"]
        title=Text(cfg.get("title","二次函数的开口"),font="Microsoft YaHei",
                   font_size=26 if portrait else 38,color=WHITE)
        if title.width > self.camera.frame_width-.6:
            title.scale_to_fit_width(self.camera.frame_width-.6)
        title.to_edge(UP,buff=.32)
        heading=Text(f"y = ax²     a : {_fmt(start)} → {_fmt(end)}",font="Microsoft YaHei",
                     font_size=23 if portrait else 30,color=YELLOW)
        if heading.width > self.camera.frame_width-.5:
            heading.scale_to_fit_width(self.camera.frame_width-.5)
        heading.next_to(title,DOWN,buff=.2)
        xr=[-3.5,3.5,1]
        yr=[-5,5,2] if start*end<0 else ([-1,6,1] if start>0 else [-6,1,1])
        axes=Axes(x_range=xr,y_range=yr,x_length=3.45 if portrait else 9.4,
                  y_length=4.05 if portrait else 4.45,
                  axis_config={"color":MUTED,"include_numbers":False}).shift(DOWN*.1)
        ticks=_numbers(axes,xr,yr,15 if portrait else 21)
        for axis,label,direction in [(axes.x_axis,"x",RIGHT),(axes.y_axis,"y",LEFT)]:
            ticks.append(Text(label,font="Microsoft YaHei",font_size=20,color=MUTED)
                         .next_to(axis.get_end(),direction,buff=.14))
        a=ValueTracker(start)
        def curve():
            value=a.get_value()
            bound=(yr[1] if value>0 else -yr[0])-.32
            xmax=min(3.26,math.sqrt(bound/max(abs(value),1e-6)))
            return axes.plot(lambda x:value*x*x,x_range=[-xmax,xmax,xmax/60],color=BLUE,
                             stroke_width=6,use_smoothing=False)
        guide=curve().set_stroke(opacity=.28,width=4)
        moving=always_redraw(curve)
        self.add(title,heading,axes,*ticks,guide,moving)
        self.wait(seconds*.15)
        self.play(a.animate.set_value(end),rate_func=linear,run_time=seconds*.67)
        self.wait(seconds*.18)

class GeometryEllipseScene(Scene):
    """Centred ellipse with equal axis scale, derived foci and focal segments."""

    def construct(self):
        from manim import Ellipse, Line
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from app.storyboard import ellipse_geometry

        cfg = _config()
        params = cfg.get("params") or {}
        g = ellipse_geometry(params)
        duration = float(cfg.get("duration", 12))
        layout = _layout(cfg)
        _apply_frame(self,cfg)
        self.camera.background_color = BACKGROUND
        portrait = layout["portrait"]
        rx, ry = g["radii"]
        xlen, ylen = (3.5,4.0) if portrait else (10.4,3.7)
        unit = min(xlen/(2.5*rx), ylen/(2.6*ry))
        hx, hy = xlen/(2*unit), ylen/(2*unit)
        xr = [-hx,hx,_tick_step(-hx,hx,6 if portrait else 12)]
        yr = [-hy,hy,_tick_step(-hy,hy,7)]
        axes = Axes(x_range=xr,y_range=yr,x_length=xlen,y_length=ylen,
                    axis_config={"color":MUTED,"include_tip":True}).shift(UP*.03)
        title = Text(cfg.get("title","椭圆"),font="Microsoft YaHei",
                     font_size=layout["font"],color=WHITE).to_edge(UP,buff=.28)
        if title.width > self.camera.frame_width-.5:
            title.scale_to_fit_width(self.camera.frame_width-.5)
        equation = Text(g["equation"],font="Microsoft YaHei",
                        font_size=25 if portrait else 34,color=YELLOW)
        if equation.width > self.camera.frame_width-.5:
            equation.scale_to_fit_width(self.camera.frame_width-.5)
        equation.next_to(title,DOWN,buff=.14)
        curve = Ellipse(width=2*rx*unit,height=2*ry*unit,color=BLUE,
                        stroke_width=6,fill_opacity=.10).move_to(axes.c2p(0,0))
        # Keep tick labels clear of the two focal-point annotations.
        horizontal = params.get("major_axis","x") == "x"
        skip_x = tuple(f[0] for f in g["foci"]) if horizontal else ()
        skip_y = tuple(f[1] for f in g["foci"]) if not horizontal else ()
        ticks = _numbers(axes,xr,yr,15 if portrait else 21,skip_x=skip_x,
                         skip_y=skip_y) if params.get("show_ticks",True) else []
        focus_points = [axes.c2p(*p) for p in g["foci"]]
        point = axes.c2p(*g["point"])
        lines = [Line(f,point,color=YELLOW,stroke_width=3) for f in focus_points]
        dots = [Dot(f,color=YELLOW,radius=.065) for f in focus_points] + [Dot(point,color=WHITE,radius=.065)]
        size=18 if portrait else 25
        directions=(DOWN+LEFT,DOWN+RIGHT) if params.get("major_axis","x")=="x" else (LEFT+DOWN,RIGHT+UP)
        labels=[_legible(Text(label,font="Microsoft YaHei",font_size=size,color=YELLOW)
                .next_to(f,d,buff=.13)) for label,f,d in zip(("F₁","F₂"),focus_points,directions)]
        labels.append(_legible(Text("P",font="Microsoft YaHei",font_size=size,color=WHITE)
                               .next_to(point,UP+RIGHT,buff=.12)))
        foot=Text(f"PF₁ + PF₂ = 2a = {_fmt(2*g['a'])}     c² = a² − b²",
                  font="Microsoft YaHei",font_size=20 if portrait else 30,color=YELLOW)
        if foot.width>self.camera.frame_width-.5:
            foot.scale_to_fit_width(self.camera.frame_width-.5)
        foot.next_to(axes,DOWN,buff=.26)
        self.add(title,equation)
        self.play(Create(axes),*map(FadeIn,ticks),run_time=duration*.23)
        self.play(Create(curve),run_time=duration*.25)
        self.play(*map(Create,lines),*map(FadeIn,dots+labels),run_time=duration*.25)
        self.play(Write(foot),run_time=duration*.13)
        self.wait(duration*.14)
