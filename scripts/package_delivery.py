"""Build a source snapshot and a standalone offline portfolio."""
import json
import re
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
TITLES = dict(voice="圆的方程", physics="自由落体的位移", geometry="勾股定理",
              algebra="二次函数", biology="光合作用", history="工业革命")
PATTERNS = [
    "app/assets.html", "app/assets.js",
    "app/*.py", "app/workbench.html", "app/studio.js", "app/demo.html", "app/creator.css", "app/creator.js", "启动演示.cmd", "tests/test_*.py", "tests/conftest.py",
    "scripts/*.py", "scripts/env.ps1", "scripts/start-creator.ps1", "skills/*/SKILL.md", "skills/catalog.json",
    "assets/katex/*.js", "assets/katex/*.css", "assets/katex/LICENSE",
    "assets/katex/VERSION.txt", "assets/katex/fonts/*.woff2",
    "eval/topics.json", "eval/retrieval.json", "examples/*/storyboard.json",
    "requirements-p0.lock.txt", "requirements-manim.lock.txt", ".gitignore",
    "docs/delivery.md", "docs/final-acceptance.md",
]


def build(samples):
    out = ROOT / "output" / ("delivery-" + samples.name)
    out.mkdir(parents=True, exist_ok=True)
    checks = json.loads((samples / "checks.json").read_text(encoding="utf8"))
    with ZipFile(out / "source.zip", "w", ZIP_DEFLATED) as z:
        for pattern in PATTERNS:
            files = sorted(ROOT.glob(pattern))
            if not files:
                raise FileNotFoundError(pattern)
            for path in files:
                if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
                    raise ValueError(path)
                if re.search(rb"sk-[A-Za-z0-9_-]{24,}", path.read_bytes()):
                    raise ValueError(f"Check credential-like string in {path}")
                z.write(path, path.relative_to(ROOT))
        z.writestr("README.md", "# EduVideo Agent\n\n[安装、架构与验收](docs/delivery.md)\n")
    cards = []
    with ZipFile(out / "portfolio.zip", "w", ZIP_DEFLATED) as z:
        for key, title in TITLES.items():
            for ext in (".png", ".mp4", ".srt"):
                z.write(samples / (key + ext), key + ext)
            row = checks[key]
            sound = "缓存配音" if key == "voice" else "静音"
            cards.append(f"""<button onclick="pick(this)" data-key="{key}">
            <img alt="" src="{key}.png"><span>{title}<small>{sound} · {row['seconds']:.1f} 秒</small></span></button>""")
        page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EduVideo Agent | 教学视频作品集</title>
<style>
*{box-sizing:border-box}body{background:#0b1726;color:#eff5ff;font:16px system-ui;margin:4% auto;padding:0 4%;max-width:1350px}
header,small{color:#7ee4cf;letter-spacing:.06em}h1{font-size:clamp(24px,4vw,42px);margin:10px 0 24px}
main,nav{display:grid;gap:12px}main{grid-template-columns:minmax(0,1fr) 280px;align-items:start}
video{width:100%;background:#060d17;aspect-ratio:16/9;border-radius:12px}
button{display:flex;align-items:center;gap:14px;text-align:left;border:1px solid #2a4056;border-radius:10px;padding:7px;background:#132439;color:white;font:inherit;cursor:pointer}
button:hover,button[aria-pressed=true]{border-color:#7ee4cf;background:#203e4a}
img{width:92px;height:55px;object-fit:contain;background:#091421}small{display:block;font-size:12px;margin-top:5px}
p{color:#afc2d7;line-height:1.8}@media(max-width:780px){main{grid-template-columns:1fr}nav{grid-template-columns:repeat(auto-fit,minmax(155px,1fr))}img{width:45px}}
</style><header>EDUVIDEO AGENT　 /　 教学视频作品集</header><h1>从一道题到一段讲解</h1>
<main><section><video controls playsinline preload="metadata" src="voice.mp4" poster="voice.png"></video>
<p>选择右侧或下方样片播放。圆的方程使用缓存配音，其余五段为静音渲染。点击全屏可查看竖屏细节。</p>
<p>6 段样片 · 4 种预设 · 最大音视频流时长差 """ + str(round(max(r["av_delta"] for r in checks.values()) * 1000)) + """ 毫秒</p></section>
<nav>""" + "".join(cards) + """</nav></main>
<script>
const v=document.querySelector("video"), buttons=document.querySelectorAll("button")
buttons[0].setAttribute("aria-pressed","true")
function pick(b){
 buttons.forEach(x=>x.setAttribute("aria-pressed",String(x===b)))
 v.poster=b.dataset.key+".png"
 v.src=b.dataset.key+".mp4"
 v.play().catch(()=>{})
}
</script></html>"""
        z.writestr("index.html", page)
        z.write(samples / "checks.json", "checks.json")
    print(out)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
