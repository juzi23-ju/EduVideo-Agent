"""HTML+KaTeX renderer (docs/rendering-design.md route B).

Deterministic frames: fixed canvas (1920x1080 default, 1080x1920
portrait via --aspect 9:16), deviceScaleFactor=1,
no wall-clock animation; one frame per narration step (static pages
are a single frame + duration handed to FFmpeg).
KaTeX is vendored locally in assets/katex/ -- no CDN, works offline.
LaTeX is pre-validated with throwOnError; bad formulas abort the run
instead of being screenshotted into the video.
"""
from __future__ import annotations

import html as html_lib
import json
from pathlib import Path

from .storyboard import Scene

ROOT = Path(__file__).resolve().parents[1]
KATEX_DIR = ROOT / "assets" / "katex"


class LatexError(ValueError):
    pass


class OverflowError_(ValueError):
    pass


def formula_density(step_count: int) -> str:
    """CSS density class for formula_steps pages.

    <=5 steps keep the base type size; 6/7/8+ steps shrink title,
    formula font, row padding and gaps so every row stays above the
    burned-in subtitle band (7-step circle page overflowed before).
    """
    if step_count <= 5:
        return ""
    return f"dense-{min(step_count, 8)}"


def _density_css(portrait: bool) -> str:
    # (h1, formula, step padding, gap, steps margin-top, badge px)
    if portrait:
        tiers = {6: (54, 36, "14px 22px", 16, 26, 46),
                 7: (50, 34, "12px 22px", 14, 22, 44),
                 8: (46, 31, "10px 20px", 12, 18, 40)}
        compact = (42, 28, "8px 18px", 10, 14, 38)
    else:
        tiers = {6: (46, 36, "9px 28px", 10, 20, 44),
                 7: (42, 32, "7px 26px", 8, 18, 40),
                 8: (38, 28, "6px 24px", 6, 14, 36)}
        compact = (36, 25, "5px 22px", 5, 12, 34)
    rules = []
    for n, (h1, formula, pad, gap, margin, badge) in tiers.items():
        rules.append(
            f".wrap.dense-{n} h1 {{ font-size:{h1}px; }}\n"
            f".wrap.dense-{n} .kicker {{ margin-bottom:14px; }}\n"
            f".wrap.dense-{n} .steps {{ margin-top:{margin}px; gap:{gap}px; }}\n"
            f".wrap.dense-{n} .step {{ padding:{pad}; }}\n"
            f".wrap.dense-{n} .step .formula {{ font-size:{formula}px; }}\n"
            f".wrap.dense-{n} .step .no {{ flex:0 0 {badge}px; height:{badge}px; "
            f"font-size:{badge - 14}px; }}")
    h1, formula, pad, gap, margin, badge = compact
    rules.append(
        f".wrap.compact h1 {{ font-size:{h1}px; }}\n"
        f".wrap.compact .kicker {{ margin-bottom:10px; }}\n"
        f".wrap.compact .steps {{ margin-top:{margin}px; gap:{gap}px; }}\n"
        f".wrap.compact .step {{ padding:{pad}; }}\n"
        f".wrap.compact .step .formula {{ font-size:{formula}px; }}\n"
        f".wrap.compact .step .no {{ flex:0 0 {badge}px; height:{badge}px; "
        f"font-size:{badge - 14}px; }}")
    return "\n".join(rules) + "\n"


def _css(width: int, height: int) -> str:
    portrait = height > width
    if portrait:
        # 1080x1920: narrower measure, larger relative type, deep bottom
        # padding keeps formulas clear of the burned-in subtitle band.
        pad, h1, title_h1, formula = "72px 64px 340px", 62, 88, 40
        kicker, subtitle, note, big = 30, 40, 36, 64
        step_pad, gap = "18px 26px", 20
    else:
        pad, h1, title_h1, formula = "46px 130px 190px", 54, 96, 43
        kicker, subtitle, note, big = 30, 42, 38, 76
        step_pad, gap = "13px 34px", 15
    return f"""
* {{ margin:0; padding:0; box-sizing:border-box; }}
html,body {{ width:{width}px; height:{height}px; overflow:hidden; }}
body {{ background:#0f1b2d; color:#f2f5f9; font-family:"Microsoft YaHei","Noto Sans SC",sans-serif; }}
.wrap {{ width:{width}px; height:{height}px; padding:{pad}; display:flex; flex-direction:column; }}
.kicker {{ color:#f5b942; font-size:{kicker}px; letter-spacing:6px; margin-bottom:26px; }}
h1 {{ font-size:{h1}px; font-weight:700; line-height:1.25; }}
.title-page {{ justify-content:center; align-items:center; text-align:center; }}
.title-page h1 {{ font-size:{title_h1}px; }}
.title-page .subtitle {{ margin-top:44px; font-size:{subtitle}px; color:#b9c7d9; }}
.title-page .rule {{ width:220px; height:8px; background:#f5b942; border-radius:4px; margin-top:56px; }}
.steps {{ margin-top:34px; display:flex; flex-direction:column; gap:{gap}px; }}
.step {{ display:flex; align-items:center; gap:30px; padding:{step_pad}; border-radius:18px;
        background:rgba(255,255,255,0.045); border:2px solid transparent; }}
.step .no {{ flex:0 0 50px; height:50px; border-radius:50%; background:#233650; color:#b9c7d9;
            font-size:30px; display:flex; align-items:center; justify-content:center; }}
.step .formula {{ font-size:{formula}px; line-height:1.3; white-space:nowrap; }}
.step.current {{ background:rgba(245,185,66,0.14); border-color:#f5b942; }}
.step.current .no {{ background:#f5b942; color:#0f1b2d; font-weight:700; }}
.step.future {{ opacity:0.16; }}
.step.small .formula {{ font-size:{formula - 7}px; }}
.note {{ margin-top:48px; font-size:{note}px; color:#b9c7d9; line-height:1.6; }}
.conclusion .big {{ margin-top:70px; text-align:center; font-size:{big}px; padding:56px 40px;
                   background:rgba(245,185,66,0.12); border:2px solid #f5b942; border-radius:22px; }}
""" + _density_css(portrait) + """
.lecture{justify-content:center;overflow-wrap:anywhere;text-wrap:balance}
.lecture .speech{font-size:58px;line-height:1.55;margin-top:44px;padding-left:38px;
border-left:8px solid var(--accent,#f5b942);white-space:pre-wrap}
@media(orientation:landscape){.lecture.with-clip{padding-right:55%}}
@media(orientation:portrait){.lecture.with-clip{padding-top:62vw}}
"""


def _page(body: str, width: int = 1920, height: int = 1080, preset="classic") -> str:
    from .presets import style
    katex_css = (KATEX_DIR / "katex.min.css").as_uri()
    katex_js = (KATEX_DIR / "katex.min.js").as_uri()
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<link rel="stylesheet" href="{katex_css}"><style>{_css(width, height)}{style(preset)}</style></head>
<body>{body}<script src="{katex_js}"></script>
<script>
window.renderFormulas = function() {{
  document.querySelectorAll('[data-latex]').forEach(function(el) {{
    katex.render(el.getAttribute('data-latex'), el, {{throwOnError:true, displayMode:false}});
  }});
  return true;
}};
window.validateLatex = function(list) {{
  var errors = [];
  list.forEach(function(tex, i) {{
    try {{ katex.renderToString(tex, {{throwOnError:true}}); }}
    catch (e) {{ errors.push(i + ': ' + e.message); }}
  }});
  return errors;
}};
</script></body></html>"""


def _scene_body(scene: Scene, current: int) -> str:
    title = html_lib.escape(scene.title)
    if scene.template == "narrative":
        text = html_lib.escape(scene.steps[0].say)
        tag = html_lib.escape(scene.kicker or "讲解")
        layout = "with-clip" if scene.shot else ""
        return (f'<div class="wrap lecture {layout}"><div class="kicker">{tag}</div>'
                f'<h1>{title}</h1><div class="speech">{text}</div></div>')
    if scene.template == "title":
        sub = html_lib.escape(scene.subtitle or "")
        kicker = html_lib.escape(scene.kicker or "EDUVIDEO")
        return (f'<div class="wrap title-page"><div class="kicker">{kicker}</div>'
                f'<h1>{title}</h1><div class="subtitle">{sub}</div><div class="rule"></div></div>')
    if scene.template == "conclusion":
        step = scene.steps[current]
        note = html_lib.escape(step.text or "")
        return (f'<div class="wrap conclusion"><div class="kicker">结论</div><h1>{title}</h1>'
                f'<div class="big" data-latex="{html_lib.escape(step.latex or "", quote=True)}"></div>'
                f'<div class="note">{note}</div></div>')
    # formula_steps: all steps visible, current highlighted, future faded
    rows = []
    for i, step in enumerate(scene.steps):
        cls = "step current" if i == current else ("step future" if i > current else "step")
        rows.append(
            f'<div class="{cls}"><div class="no">{i + 1}</div>'
            f'<div class="formula" data-latex="{html_lib.escape(step.latex or "", quote=True)}"></div></div>')
    density = formula_density(len(scene.steps))
    wrap_cls = f"wrap {density}".strip()
    return (f'<div class="{wrap_cls}"><div class="kicker">推导</div><h1>{title}</h1>'
            f'<div class="steps">{"".join(rows)}</div></div>')


class HtmlRenderer:
    def __init__(self, width: int = 1920, height: int = 1080):
        if not (KATEX_DIR / "katex.min.js").exists():
            raise FileNotFoundError(f"KaTeX not vendored at {KATEX_DIR}")
        self.width, self.height = width, height
        self.repairs = []
        self._pw = None
        self._browser = None
        self._page = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self._page = self._browser.new_page(
            viewport={"width": self.width, "height": self.height}, device_scale_factor=1)
        return self

    def __exit__(self, *exc):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def _load(self, body: str) -> None:
        # file:// page so the vendored KaTeX script/fonts can load
        # (set_content's about:blank origin blocks file:// subresources).
        tmp = ROOT / ".tmp" / "render"
        tmp.mkdir(parents=True, exist_ok=True)
        import uuid
        page_file = tmp / (uuid.uuid4().hex + ".html")
        page_file.write_text(_page(body, self.width, self.height, self.preset), encoding="utf-8")
        try:
            self._page.goto(page_file.as_uri(), wait_until="load")
        finally:
            page_file.unlink(missing_ok=True)

    def validate(self, latex_list: list[str]) -> None:
        """Pre-render KaTeX check; raises LatexError listing bad formulas."""
        self._load("<div></div>")
        errors = self._page.evaluate("list => window.validateLatex(list)", latex_list)
        if errors:
            raise LatexError("KaTeX validation failed: " + "; ".join(errors))

    preset = "classic"
    background: Path | None = None

    def render_scene_frames(self, scene: Scene, out_dir: Path) -> list[Path]:
        """One PNG per step (title page: single frame repeated by caller durations)."""
        try:
            return self._render(scene, out_dir)
        except OverflowError_:
            if scene.template != "formula_steps" or len(scene.steps) < 2:
                raise
        from dataclasses import replace
        frames = []
        for i, step in enumerate(scene.steps):
            single = replace(scene, title=f"{scene.title} · {i+1}/{len(scene.steps)}", steps=[step])
            frames.extend(self._render(single, out_dir / str(i)))
        self.repairs.append(dict(scene_id=scene.scene_id, action="split_steps", pages=len(frames)))
        return frames

    def _render(self, scene, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        frames: list[Path] = []
        indices = [0] if scene.template == "title" else list(range(len(scene.steps)))
        for idx in indices:
            self._load(_scene_body(scene, idx))
            if self.background:
                import base64
                import mimetypes
                mime = mimetypes.guess_type(self.background.name)[0]
                data = base64.b64encode(self.background.read_bytes()).decode("ascii")
                from .presets import palette
                self._page.evaluate("""async ([src,bg]) => {
                    const image = new Image();
                    image.src = src;
                    try { await image.decode(); } catch { return; }
                    document.body.style.background =
                        'linear-gradient('+bg+'cc,'+bg+'f2),url(' + src + ') center/cover';
                }""", [f"data:{mime};base64,{data}",palette(self.preset)["bg"]])
            self._page.evaluate("async () => { await document.fonts.ready; window.renderFormulas(); }")
            if self.preset == "focus" and scene.template == "formula_steps":
                self._page.locator(".current .no").evaluate(
                    "(el, text) => el.textContent=text", f"{idx+1} / {len(scene.steps)}")
            if scene.template == "narrative":
                fits = self._page.evaluate("""() => {
                    const box=document.querySelector('.lecture'), el=box.querySelector('.speech');
                    const bottom=innerHeight-parseFloat(getComputedStyle(box).paddingBottom);
                    for(let n=58;n>=26;n-=2){
                      el.style.fontSize=n+'px';
                      if(el.getBoundingClientRect().bottom<=bottom+1 && box.scrollHeight<=box.clientHeight+1)return true;
                    }
                    return false;
                }""")
                if not fits:
                    raise OverflowError_(f"scene {scene.scene_id}: shorten narration")
            self._shrink_to_fit(scene)
            frame = out_dir / f"frame_{idx:06d}.png"
            self._page.screenshot(path=str(frame))
            frames.append(frame)
        return frames

    def _shrink_to_fit(self, scene: Scene) -> None:
        """Overflow check (horizontal + vertical): shrink, else raise.

        Vertical: the steps block must end above the subtitle reserve
        (wrap bottom padding: 190px landscape / 340px portrait). The
        density classes handle the common case; .compact is the
        fallback for tall formulas (fractions/roots) before giving up.
        """
        def overflows() -> bool:
            return self._page.evaluate(
                """() => {
                  const horiz = Array.from(
                    document.querySelectorAll('.formula,.big'))
                    .some(el => el.scrollWidth > el.clientWidth + 4);
                  const steps = document.querySelector('.steps');
                  const wrap = document.querySelector('.wrap');
                  let vert = false;
                  if (steps && wrap) {
                    const reserve = parseFloat(
                      getComputedStyle(wrap).paddingBottom) || 0;
                    vert = steps.getBoundingClientRect().bottom
                      > window.innerHeight - reserve + 2;
                  }
                  return horiz || vert;
                }""")

        if overflows():
            self._page.evaluate(
                "document.querySelectorAll('.step')"
                ".forEach(el => el.classList.add('small'));"
                "document.querySelector('.wrap')?.classList.add('compact')")
            if overflows():
                raise OverflowError_(
                    f"scene {scene.scene_id}: formula overflows canvas")
