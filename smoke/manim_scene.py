from manim import Axes, Circle, Create, FadeIn, Scene, Text, BLUE, DOWN, UP, YELLOW


class EduVideoSmoke(Scene):
    def construct(self):
        title = Text("教育视频冒烟测试", font="Microsoft YaHei", font_size=36)
        title.to_edge(UP)
        axes = Axes(x_range=[-3, 3, 1], y_range=[-2, 2, 1], x_length=6, y_length=3.5)
        circle = Circle(radius=1.0, color=BLUE)
        label = Text("圆与坐标轴", font="Microsoft YaHei", font_size=24, color=YELLOW)
        label.next_to(circle, DOWN)
        self.play(FadeIn(title), run_time=0.5)
        self.play(Create(axes), Create(circle), run_time=1.0)
        self.play(FadeIn(label), run_time=0.5)
        self.wait(0.5)
