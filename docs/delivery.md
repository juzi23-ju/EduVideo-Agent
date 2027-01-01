# EduVideo Agent 交付指南

输入知识点或讲稿，生成可以逐幕校对的教学视频。系统把讲解词、画面参数和时间安排拆开，方便定位一道题在哪一步出错。

## 运行路径

```mermaid
flowchart TD
 A[FastAPI 工作台或 CLI] --> B{任务模式}
 B -->|普通流程| C[结构化分镜]
 B -->|导演模式| D[教学技能与导演规划]
 D --> E[MCP 本地工具]
 E --> C
 C --> F[分镜与数学检查]
 F --> G[配音和时长]
 G --> H[HTML / KaTeX 或 Manim]
 H --> I[FFmpeg 合成与字幕]
 I --> J[评估报告]
 J -->|导演可在预算内重做| D
 J --> K[成片与任务统计]
```

| 排查问题 | 先看哪里 |
|---|---|
| 工具调用、计划和重做 | app/director.py、app/director_tools.py、app/skills.py |
| 公式或图形不正确 | app/storyboard.py、app/math_checks.py、app/manim_scenes.py |
| 画面、语音或字幕错位 | app/render_html.py、app/compose.py、app/subtitles.py |
| 素材不相关 | app/multimodal.py、app/materials.py、eval/retrieval.json |
| 任务中断、费用与追踪 | app/main.py、app/budget.py、app/observability.py |

## Windows 本机部署

建议使用 Python 3.11、PowerShell 和微软雅黑字体。先将 ffmpeg.exe 和 ffprobe.exe 放入项目的 `.tools\ffmpeg\bin`。也可将 EDUVIDEO_TOOLS_DIR 设为已有工具根目录。首次安装需要可用的软件源和浏览器下载环境。

```powershell
. ./scripts/env.ps1
py -3.11 -m venv .venv
py -3.11 -m venv .venv-manim
& ./.venv/Scripts/python.exe -m pip install -r requirements-p0.lock.txt
& ./.venv-manim/Scripts/python.exe -m pip install -r requirements-manim.lock.txt
& ./.venv/Scripts/python.exe -m playwright install chromium
& ./.venv/Scripts/python.exe -m pytest tests -q --basetemp=".tmp/suite-$([guid]::NewGuid())"
& ./.venv/Scripts/python.exe -m scripts.acceptance
& ./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

打开 http://127.0.0.1:8765/health 检查服务，再访问根路径。每个新终端先加载 env.ps1。保持单进程，只监听本机。离线验收不需要密钥。源码包不含语音缓存，复现有声演示请播放作品集。在线任务会产生费用，启用前检查服务凭据和预算。

## 交付边界

源码快照包含工作区实现、测试、锁文件、KaTeX 及其许可、技能、评测数据和示例分镜。首次安装命令供迁移参考，本机已验证的范围见[验收报告](final-acceptance.md)。如果需要公开发布，先确认项目授权和配音使用范围。运行数据、原始素材、凭据及费用账本留在本机。
