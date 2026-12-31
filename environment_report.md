# EduVideo Agent 环境报告（P0）

- 日期：2026-12-31
- 执行者：小Z（zzz）经 Tailscale + SSH 直接在 Juzi 上执行，未派小C/小D
- 依据：《EduVideo Agent｜Windows 本机环境安装与 AI 交接清单 V1.0》，只执行 P0
- 项目根目录：`D:\Projects\EduVideoAgent`
- 结论：P0 环境已装好并通过 7/7 冒烟测试；ComfyUI API 已实测可达，图片生成未运行；P1 未安装

## 1. 实机盘点

| 项 | 实测 |
|---|---|
| 机器 | Lenovo 83DG（拯救者 Y7000P 2024） |
| 系统 | Windows 10 Home China 2009，build 26300，64 位 |
| CPU | Intel Core i7-14650HX，16 核 / 24 线程 |
| 内存 | 16GB（16,944,848,896 字节）；ComfyUI 启动检查时空闲约 4.0GB |
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU，8188MiB |
| 驱动 | 616.64，nvidia-smi 显示 CUDA UMD 13.4（驱动支持能力，不等于装了 CUDA Toolkit） |
| C 盘 | 300GB，安装前空 52.8GB，安装后空 52.7GB |
| D 盘 | 322.3GB，安装前空 239.7GB，安装后空 237.5GB |
| E 盘 | 329.4GB，空 155.9GB（未使用） |

项目总占用约 2.74GB：`.venv` 0.23GB、`.venv-manim` 0.31GB、
`.tools` 1.55GB、`.cache` 0.65GB。远低于清单 25–40GB 启动预留。

## 2. 已有软件：复用，未重复安装

| 软件 | 路径 / 版本 | 说明 |
|---|---|---|
| Git | `D:\develop\git\Git\cmd\git.exe`，2.55.0.windows.2 | 复用 |
| Node.js / npm | `D:\develop\node_js`，Node v24.18.0 / npm 11.16.0 | 复用；Remotion 未装（P1 可选） |
| uv | `C:\Users\34484\.local\bin\uv.exe`，0.13.10 | 已有二进制直接复用，未重装；其缓存改走 D 盘项目内 |
| ComfyUI | `D:\AI\ComfyUI\ComfyUI_windows_portable`，0.47.0 | 未改其 Python/torch/工作流/端口配置 |
| ComfyUI Python | `python_embeded\python.exe`，3.13.14 | 仅 ComfyUI 自用 |
| ComfyUI torch | 2.14.1+cu130，`torch.cuda.is_available()=True` | 已实测 |
| 字体 | 微软雅黑、黑体、宋体、Noto Sans/Serif SC | 中文渲染已实测无乱码 |
| Docker | 29.9.3（C 盘 Program Files） | 已有，本项目 P0 不使用 |

已有但**不复用**的：

- 全局 Python 3.14.4（`D:\develop\py`）：版本太新且是全局环境，不动、不依赖。
- 别的项目里的 Python 3.12.16（C 盘桌面项目 `.tools`）：不跨项目依赖。
- B 站自带 FFmpeg 3.0.1（C 盘 AppData）：太旧、没有 ffprobe、没有 NVENC，不适合做项目依赖，未动它。
- Blender / ComfyUI 自带 Python：各自专用，不拿来建项目环境。

## 3. 新装内容（全部在 D 盘项目内）

### Python 3.11 独立环境

- CPython 3.11.18，由 uv 安装到
  `D:\Projects\EduVideoAgent\.tools\python\cpython-3.11.18-windows-x86_64-none\python.exe`
- 主环境 `.venv`、Manim 环境 `.venv-manim` 均基于它，带 pip（seed）。
- 注意：这个 Python 是 uv 管理的隔离安装，没有注册到 Windows `py` 启动器；
  后续 AI 请用 `.venv\Scripts\python.exe` 或先跑 `scripts\env.ps1`，不要指望 `py -3.11`。

### 主环境 `.venv` 核心包

fastapi 0.170.8、uvicorn 0.58.0、pydantic 2.14.4、httpx 0.29.0、
python-dotenv 1.2.5、numpy 2.4.6、pillow 13.0.0、pytest 9.2.0、
pytest-asyncio 1.5.0、ruff 0.17.8、psutil 7.2.2、playwright 1.66.1。
完整锁定见 `requirements-p0.lock.txt`，`pip check` 无破损。

### Manim 环境 `.venv-manim`

Manim Community 0.22.1（manimpango 0.7.1、pycairo 1.29.2、scipy 1.17.1 等）。
完整锁定见 `requirements-manim.lock.txt`，`pip check` 无破损。
LaTeX 未安装：普通 `Text` 中文渲染可用，`MathTex` 公式暂不可用。

### Playwright Chromium

Chrome for Testing 161.0.8219.4（playwright chromium v1260）+ Headless Shell，
装在 `.tools\playwright-browsers`。只装了 Chromium，未装 Firefox/WebKit。

### FFmpeg / ffprobe

- 路径：`.tools\ffmpeg\bin\ffmpeg.exe` / `ffprobe.exe`
- 版本：N-131207-gda8c815cd5-20261230（BtbN win64 GPL 构建）
- 来源：`https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip`
- 下载包 SHA256：`46ED6287B045BB6C8B863748E4F60F514761994253CCE549736746F55F4A581F`
- 已验证：libx264、AAC、h264_nvenc 编码器存在；subtitles、drawtext 滤镜存在。
- 这是 GPL 构建，分发时注意许可证义务；许可证文件在 `.tools\ffmpeg` 下。

### 缓存与临时文件重定向

`scripts\env.ps1` 把以下全部指向 D 盘项目内，避免写 C 盘：
`UV_CACHE_DIR`、`UV_PYTHON_INSTALL_DIR`、`UV_PYTHON_BIN_DIR`、`PIP_CACHE_DIR`、
`PLAYWRIGHT_BROWSERS_PATH`、`MPLCONFIGDIR`、`XDG_CACHE_HOME`、`TEMP`/`TMP`。
同时设置 `PYTHONUTF8=1`（否则中文输出在 GBK 控制台会报错，冒烟时已踩到并修复）。

## 4. ComfyUI 现状

- 路径：`D:\AI\ComfyUI\ComfyUI_windows_portable`，版本 0.47.0
- 模型：`checkpoints\sd_xl_turbo_1.0_fp16.safetensors`（6.46GB），
  另有 vae_approx 小文件；模型目录总计约 6.48GB。未下载任何新模型。
- 工作流：`user\default\workflows\` 下有 2 个（SDXL-Turbo-入门、Codex-Stone-Trial）；
  无第三方自定义节点。
- API 实测（2026-12-31）：以隐藏窗口启动、仅监听 127.0.0.1:8188，
  `/system_stats`、`/queue`、`/models/checkpoints` 均正常返回，
  识别到 RTX 4060 与 sd_xl_turbo checkpoint；检查后已停止进程，
  8188 端口已释放，显存回到约 1189MiB 基线。
- **图片生成未运行**：连接已验证、渲染未验证。低分辨率生成测试需 tony 明确点头后执行。
- SDXL Turbo 模型许可证本轮未核验，商用前需单独确认。

## 5. 冒烟测试（7/7 通过，实测非只看版本）

运行：`. D:\Projects\EduVideoAgent\scripts\env.ps1` 后
`.venv\Scripts\python.exe smoke\run_smoke.py`

| # | 检查 | 结果 |
|---|---|---|
| 1 | 核心包导入 | PASS，Python 3.11.18 |
| 2 | SQLite FTS5 + foreign_keys | PASS，中文写入与 MATCH 查询命中 |
| 3 | FastAPI `/health` 真 HTTP | PASS，200 `{"status":"ok"}`，测后已停服务 |
| 4 | FFmpeg libx264+AAC 生成 2 秒测试片 | PASS，ffprobe 确认 h264+aac |
| 5 | Manim 中文标题+坐标轴+圆低清渲染 | PASS，2.53 秒 MP4 |
| 6 | Playwright Chromium 本地 HTML 截图 | PASS，1280×720 PNG，中文正常 |
| 7 | FFmpeg 拼接 Manim 片段+HTML 帧片段 | PASS，4.53 秒 MP4，h264+aac |

产物在 `smoke\`：`ffmpeg_test.mp4`、`manim_test.mp4`、`html_test.png`、
`combined.mp4`、`smoke_report.md`、`smoke_results.json`。
冒烟中修掉两个真问题：Manim `to_edge` 方向参数写错、中文输出 GBK 编码崩溃。

## 6. 未安装 / 未验证（P1，启用前先报下载量与费用）

| 项 | 状态 | 原因 / 粗略预算 |
|---|---|---|
| LaTeX（TeX Live/MiKTeX） | 未装 | 只为 MathTex 公式；先用 Text，完整套件太大 |
| Remotion | 未装 | 与 Playwright 路线重叠；Node 已有，许可待核 |
| 独立 PyTorch `.venv-ml` | 未装 | ComfyUI 已有可用 torch，避免重复；预留 4–10GB |
| CLIP / OpenCLIP 权重 | 未装 | 图文匹配后续功能；预留 0.5–2GB |
| faster-whisper ASR | 未装 | 语音转文字后续功能；预留 0.3–2GB |
| 本地 VLM 2B–3B | 未装 | 8GB 显存与 ComfyUI 抢资源；预留 3–8GB |
| 云端 LLM/VLM/TTS | 未调用 | 收费，默认关闭，`MAX_JOB_BUDGET=0` |
| 新图片/视频大模型 | 未下载 | 已有 SDXL Turbo；文生视频大模型首轮禁止 |
| CUDA Toolkit | 未装 | 现有 torch 自带 CUDA 组件，无编译需求 |
| GPU 驱动升级 | 未做 | 现驱动工作正常，不擅自升级 |
| ComfyUI 图片生成 | 未运行 | 需 tony 明确允许后做低分辨率测试 |
| MathTex 公式渲染 | 未验证 | 无 LaTeX，标记待安装 |

## 7. 后续 AI 开工方式

```powershell
. D:\Projects\EduVideoAgent\scripts\env.ps1
cd D:\Projects\EduVideoAgent
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
# 健康检查 http://127.0.0.1:8765/health
.\.venv\Scripts\python.exe smoke\run_smoke.py   # 复跑冒烟
```

约束：GPU 任务并发=1；不改 ComfyUI 自带环境；不把密钥写进仓库；
装新包前先查已有、缓存走 D 盘；P1 先报下载量/费用等 tony 确认；
下载走本机代理 127.0.0.1:7897（env.ps1 里有注释行，需要时打开）。

## 8. 文件清单

- `environment_report.md`（本文件）
- `requirements-p0.lock.txt`、`requirements-manim.lock.txt`
- `.env.example`、`.env`（无密钥，安全默认值）、`.gitignore`
- `scripts\env.ps1`、`app\main.py`（最小 /health 服务）
- `smoke\`（冒烟脚本、场景、HTML、产物、报告）
- `logs\`（安装与 ComfyUI 检查日志）

## 9. 追加决策（2026-12-31 晚）

tony 拍板：CLIP 与 VLM 不装本地模型，改走阿里云百炼在线平替
（向量 `qwen3-vl-embedding`、视觉判断 `qwen3-vl-flash` 默认 /
`qwen3-vl-plus` 升级），独立 PyTorch 环境不建。
ASR 同样走百炼平替（`paraformer-v2` 默认、`qwen3-asr-flash` 升级），
TTS 同样走百炼平替（`cosyvoice-v3.5-flash` 默认、`cosyvoice-v3.5-plus` 升级，按句合成缓存）。
设计见 `docs/model-services-design.md`。收费调用默认关闭（预算 0），
尚未实现、尚未调用，第一次真实调用前由 tony 定预算上限。
公式渲染定为 HTML+KaTeX（不装 LaTeX 大套件），设计见 `docs/rendering-design.md`，KaTeX 尚未下载。
