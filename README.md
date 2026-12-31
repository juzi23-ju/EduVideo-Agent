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
