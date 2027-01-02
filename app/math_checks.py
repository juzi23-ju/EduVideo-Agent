"""Check only fully recognized equalities. Unknown forms require human review."""
import re
from fractions import Fraction

from .storyboard import StoryboardError, resolved_params

NUMBER = r"-?\d{1,12}(?:\.\d{1,10})?"
SHIFT = r"[+-]\d{1,12}(?:\.\d{1,10})?"
CIRCLE = re.compile(rf"(?:\(x({SHIFT})\)|x)\^2\+(?:\(y({SHIFT})\)|y)\^2=({NUMBER})")
ELLIPSE = re.compile(rf"\\frac\{{x\^2\}}\{{({NUMBER})\}}\+\\frac\{{y\^2\}}\{{({NUMBER})\}}=1")
ARITHMETIC = re.compile(rf"({NUMBER})([+\-*/])({NUMBER})=({NUMBER})")
VERTEX = re.compile(rf"(?:V|顶点|\\text\{{顶点\}})=?\(({NUMBER}),({NUMBER})\)")


def expanded_circle(expr, params, label):
    # Canonical general form, allowing absent zero terms.
    pattern = rf"x\^2\+y\^2(?:({SHIFT}|[+-])x)?(?:({SHIFT}|[+-])y)?({SHIFT})?=0"
    match = re.fullmatch(pattern, expr)
    if not match:
        return False
    def coefficient(text):
        if text in ("+", "-"):
            return Fraction(text+"1")
        return Fraction(text or 0)
    d, e, f = map(coefficient, match.groups())
    x, y, r = (Fraction(str(params[k])) for k in ("center_x", "center_y", "radius"))
    if (d, e, f) != (-2*x, -2*y, x*x+y*y-r*r):
        raise StoryboardError(f"{label} 圆的一般式系数应为 {-2*x}, {-2*y}, {x*x+y*y-r*r}")
    return True


def check_board(board):
    results = []
    for scene in board.scenes:
        params = resolved_params(scene)
        for index, step in enumerate(scene.steps, 1):
            if not step.latex:
                continue
            expr = re.sub(r"\s+", "", step.latex)
            for old, new in [(r"\left", ""), (r"\right", ""), ("^{2}", "^2"),
                             (r"\times", "*"), (r"\div", "/"), (r"\cdot", "*")]:
                expr = expr.replace(old, new)
            label = f"{scene.scene_id} 第 {index} 步"
            rule = "unverified"
            if match := ARITHMETIC.fullmatch(expr):
                x, op, y, z = match.groups()
                a, b = Fraction(x), Fraction(y)
                if op == "/" and not b:
                    raise StoryboardError(f"{label} 除数不能为零")
                value = {"+": a+b, "-": a-b, "*": a*b, "/": a/b if b else None}[op]
                if value != Fraction(z):
                    raise StoryboardError(f"{label} 算式错误，应为 {value}")
                rule = "arithmetic"
            elif scene.template == "geometry_ellipse" and (match := ELLIPSE.fullmatch(expr)):
                a,b = (Fraction(str(params[k])) for k in ("a","b"))
                expected = (a*a,b*b) if params["major_axis"] == "x" else (b*b,a*a)
                if tuple(map(Fraction,match.groups())) != expected:
                    raise StoryboardError(f"{label} 椭圆标准式与半轴不符，应为分母 {expected}")
                rule = "ellipse"
            elif scene.template == "geometry_circle" and (match := CIRCLE.fullmatch(expr)):
                x, y, r2 = match.groups()
                cx, cy, radius = (Fraction(str(params[k])) for k in ("center_x", "center_y", "radius"))
                if (-Fraction(x or 0), -Fraction(y or 0), Fraction(r2)) != (cx, cy, radius**2):
                    raise StoryboardError(f"{label} 圆方程与图形不符，圆心 ({cx},{cy})，半径平方 {radius**2}")
                rule = "circle"
            elif scene.template == "geometry_circle" and expanded_circle(expr, params, label):
                rule = "circle_general"
            elif scene.template == "parabola" and (root := re.fullmatch(rf"x=({NUMBER})", expr)):
                # x alone may designate an axis or a sample point, so require an explicit root label.
                if "方程的根" in step.say or "零点为" in step.say:
                    a, b, c = (Fraction(str(params[k])) for k in "abc")
                    x = Fraction(root.group(1))
                    if a*x*x+b*x+c != 0:
                        raise StoryboardError(f"{label} 所给零点代入函数不为零")
                    rule = "quadratic_root"
            elif scene.template == "parabola" and (match := VERTEX.fullmatch(expr)):
                a, b, c = (Fraction(str(params[k])) for k in "abc")
                x = -b / (2*a)
                y = a*x*x + b*x + c
                if tuple(map(Fraction, match.groups())) != (x, y):
                    raise StoryboardError(f"{label} 顶点应为 ({x},{y})")
                rule = "vertex"
            results.append(dict(scene_id=scene.scene_id, step=index, rule=rule))
    return results
