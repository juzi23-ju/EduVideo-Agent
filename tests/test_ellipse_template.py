import math
import pytest
from app.storyboard import StoryboardError, parse_storyboard, resolved_params
from app.math_checks import check_board
from app.render_manim import TEMPLATE_SCENES
from app.scriptgen import SYSTEM_PROMPT
from app.skills import Skills


def board(params, latex=None):
    step = {"say": "看椭圆的焦点与半轴。"}
    if latex is not None:
        step["latex"] = latex
    return parse_storyboard({"title":"椭圆","scenes":[{"scene_id":"s1","route":"manim",
        "template":"geometry_ellipse","title":"椭圆","params":params,"steps":[step]}]})


@pytest.mark.parametrize("axis,xden,yden,focus", [
    ("x",25,16,((-3.,0.),(3.,0.))),
    ("y",16,25,((0.,-3.),(0.,3.))),
])
def test_ellipse_registry_geometry_and_formula(axis,xden,yden,focus):
    from app.storyboard import ellipse_geometry
    b=board(dict(a=5,b=4,major_axis=axis),r"\frac{x^2}{%d}+\frac{y^2}{%d}=1"%(xden,yden))
    p=resolved_params(b.scenes[0])
    g=ellipse_geometry(p)
    assert g["foci"]==focus and g["c"]==3
    px,py=g["point"]
    assert math.isclose(sum(math.hypot(px-x,py-y) for x,y in focus),10)
    assert check_board(b)[0]["rule"]=="ellipse"
    assert TEMPLATE_SCENES["geometry_ellipse"]=="GeometryEllipseScene"
    assert "geometry_ellipse" in SYSTEM_PROMPT
    assert not any("坐标模板" in flag for flag in Skills({"topic":"椭圆坐标"}).inspect(b.scenes))


@pytest.mark.parametrize("params", [{"a":2,"b":3},{"a":3,"b":3},{"a":0,"b":0.1},
                                    {"a":5,"b":4,"major_axis":"z"},{"a":5,"c":9}])
def test_ellipse_rejects_invalid_params(params):
    with pytest.raises(StoryboardError):
        board(params)


def test_ellipse_mismatched_equation_rejected():
    with pytest.raises(StoryboardError,match="椭圆"):
        check_board(board({"a":5,"b":4},r"\frac{x^2}{16}+\frac{y^2}{25}=1"))
