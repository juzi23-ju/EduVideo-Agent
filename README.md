# EduVideo Agent

Windows 本机教育视频 Agent 项目。环境按
`EduVideo_Agent_环境安装与AI交接清单 V1.0` 的 P0 清单搭建，
全部位于 `D:\Projects\EduVideoAgent`，缓存与浏览器也在 D 盘。

## 先读

- `environment_report.md`：实机盘点、版本、路径、未验证项
- `requirements-p0.lock.txt` / `requirements-manim.lock.txt`：锁定版本
- `smoke/smoke_report.md`：冒烟测试结果
- `docs/model-services-design.md`：CLIP/VLM/ASR/TTS 百炼平替设计（本地不装大模型）
- `docs/rendering-design.md`：Manim/HTML 双路线与 KaTeX 公式渲染设计（不装 LaTeX）

## 每次开工

```powershell
. D:\Projects\EduVideoAgent\scripts\env.ps1
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
# http://127.0.0.1:8765/health
```

- 主环境：`.venv`（Python 3.11，FastAPI / Playwright 等）
- Manim 环境：`.venv-manim`（单独隔离）
- FFmpeg：`.tools\ffmpeg\bin\ffmpeg.exe`（含 ffprobe）
- ComfyUI：复用已有 `D:\AI\ComfyUI\ComfyUI_windows_portable`，不要改它的 Python/torch
- GPU 任务并发 = 1；收费 API 默认关闭（`MAX_JOB_BUDGET=0`）
- CLIP/VLM/ASR/TTS 已定走百炼在线平替（见 docs/model-services-design.md），本地不装；
  收费调用默认关闭（预算 0），启用前 tony 定上限
- 其余 P1（Remotion/视频大模型）未安装，公式走 KaTeX 见渲染设计，启用前先汇报下载量与费用

## 最小演示流水线（2026-12-31 第一阶段）

零成本端到端：分镜 JSON → KaTeX 公式页 / Manim 图形 → FakeTTS 静音占位配音
→ 字幕烧录 → MP4。样例为一元二次方程求根公式推导（16:9，约 85 秒）。

```powershell
. D:\Projects\EduVideoAgent\scripts\env.ps1
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli examples\quadratic\storyboard.json
# 产出 output\demo-quadratic.mp4，工作文件在 output\work\demo-quadratic\
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m pytest tests -q
```

模块：`app/storyboard.py` 分镜校验、`app/render_html.py` HTML+KaTeX 逐帧截图
（KaTeX 本地 vendored 于 `assets/katex/`，不用 CDN，坏公式渲染前拦截）、
`app/render_manim.py`+`app/manim_scenes.py` Manim 图形（中文 Text，不用 MathTex）、
`app/tts_fake.py` FakeTTS、`app/tts_bailian.py` 百炼真声、`app/subtitles.py` 字幕时间轴、`app/compose.py` FFmpeg 合成。

默认配音是**静音占位**（零成本）；真声版用百炼 CosyVoice
`cosyvoice-v3-flash` 系统音色 `longxiaoxia_v3`（龙小夏），硬预算闸
累计上限默认 1 元、按句缓存、字幕按 ffprobe 实测时长对齐：

```powershell
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli examples\quadratic\storyboard.json --tts bailian --out output\demo-quadratic-voiced.mp4
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe scripts\audition_voices.py  # 三音色试听留档
```

分镜格式见 `examples/quadratic/storyboard.json` 与 `docs/rendering-design.md`。


## 第二条演示（通用性验证）

物理主题 v-t 图像面积=位移，复用同一流水线，仅新增分镜与
Manim `vt_graph` 模板：

```powershell
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli examples\physics-vt\storyboard.json --tts bailian --out output\demo-physics-vt-voiced.mp4
```
