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

## 脚本生成：知识点 → 自动分镜 → 成片（2026-12-31）

给一个知识点主题，百炼 LLM（默认 `qwen-flash`，OpenAI 兼容接口）按真实
模板约束生成 storyboard JSON，过分镜校验 + KaTeX 公式校验（不合格把错误
回喂重试，最多 2 次），然后走同一条流水线出真声成片：

```powershell
. D:\Projects\EduVideoAgent\scripts\env.ps1
# 全自动：生成分镜（存 examples\auto-geometric-series\）并渲染真声成片
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli --topic "等比数列求和公式推导" --slug auto-geometric-series --out output\demo-auto-geometric-series-voiced.mp4
# 只生成分镜不渲染：加 --generate-only；可选 --subject 学科、--duration 目标秒数、--llm-model
```

- Manim 模板有 parabola / vt_graph / function_graph / geometry_triangle / geometry_circle，
  主题不匹配时模型只能用 HTML 模板，
  prompt 明令禁止编造模板名，校验器兜底拦截。
- 费用与 TTS 共用累计 1 元硬上限账本 `output/tts-usage.json`；LLM 按
  token 保守估算（输入 0.3 元/百万、输出 3 元/百万，约公示价 2 倍，
  实际以账单为准），超限调用前拒绝。生成结果按主题哈希缓存，
  重复主题不重复调用。Key 只读环境变量 `BAILIAN_API_KEY`。
- 质量边界：校验器保证格式与 KaTeX 可渲染；数学正确性另有 LLM 自检
  （见下），仍建议人工抽查。
- 批1改进（2026-12-31，只加功能、统一验证前未出新片）：
  ①时长自动控制——生成后按讲稿估算时长，偏离目标（--duration，
  默认 80 秒）超 ±20% 时回喂 LLM 扩写/压缩，最多 2 轮；
  ②讲稿数字转中文读法——TTS 合成前把 1/2、50%、x²、q≠1 等转成
  可朗读文本（app/textnorm.py），字幕保持原文；
  ③数学自检——生成后 LLM 审校推导正确性/条件完整性/latex 与讲稿
  一致性，有问题回喂修正最多 1 轮并复检，结论存分镜同目录
  review.json，费用计入共享 1 元硬上限账本。

## 批2改进（2026-12-31，只加功能、统一验证前未出新片）

- Manim 模板参数化：分镜 manim 场景可带可选 `params`（旧分镜不写
  用默认值，效果不变）。parabola：`a/b/c` 系数（a≠0）与
  `show_roots/show_vertex/show_equation/show_ticks` 开关；vt_graph：
  `v0/v/t`（v≠v0）与 `show_labels/show_area_label/show_equation/
  show_shading` 开关。校验器按模板校验参数名/类型/范围，脚本生成
  prompt 同步告知可用参数，数值须与讲稿一致。
- 竖屏选项：`--aspect 9:16` 输出 1080×1920（默认 16:9 1920×1080；
  分镜 JSON 也可写 `"aspect": "9:16"`）。HTML 模板布局、Manim 画布、
  字幕样式（字号/边距）、合成编码均随 aspect 适配：

```powershell
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli examples\quadratic\storyboard.json --aspect 9:16 --out output\demo-quadratic-portrait.mp4
```

## 批3：VLM 审图与 ASR（接口已实现，真调用待统一验证）

- 成片审图（默认关，收费）：`--review` 按场景抽帧（FFmpeg 本地零成本），
  缩图后送百炼 `qwen3-vl-plus` 结构化检查溢出/乱码/字幕遮挡/图文一致，
  结果写工作目录 `review-frames.json`；图片哈希缓存，费用进共享 1 元硬上限
  账本（kind=vlm_review）。实现 `app/vision_review.py`
  （VisionProvider + FakeVisionProvider）。
- ASR 转写（收费）：`--asr 音频文件 [--asr-out 结果.srt]`，带时间戳分句。
  本地文件走 SDK 流式识别 `paraformer-realtime-v2`（FFmpeg 解码 16k 单声道
  分片喂帧）；`paraformer-v2` 文件转写 API 只收公网 URL，本地路径用不了，
  已实现 `transcribe_url()` 留给已托管素材。音频哈希缓存，费用按秒估算进
  共享账本（kind=asr）。实现 `app/asr_bailian.py`。
  边界：自产脚本+TTS 字幕不用 ASR（分句时长对齐更准免费），ASR 只处理
  真人口播/现成素材。
- 两项均为接口+mock 测试落地，未真调用收费 API，统一验证时再开。

## 批4：向量素材库、更多 Manim 模板、网页界面（只加功能，统一验证）

- 向量素材匹配 `app/materials.py`：素材登记（路径/类型/描述/标签）进
  SQLite `data/materials.db`（不入库），描述经百炼 `qwen3.7-text-embedding-flash`
  向量化，文本查询余弦相似度 top-k 检索；费用进共享 1 元账本
  （kind=embedding），内容哈希缓存，`--embedding fake` 为零成本确定性
  伪向量。本批只做素材库与检索，分镜引用素材留后续。

```powershell
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli --material-add 素材.png --desc "抛物线开口向上的示意图" --tags 数学,二次函数
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli --material-search "二次函数图像" --top-k 5
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli --material-list
```

- Manim 新模板：`function_graph` 通用函数图像（func_type 白名单
  sin/cos/tan/exp/log/sqrt/poly，amplitude/frequency/phase/offset/
  coeffs/x_min/x_max 参数，白名单解析禁止任意代码执行）与
  `geometry_triangle` 三角形（顶点坐标参数，边长/角度/直角标记标注）、`geometry_circle` 圆（圆心/半径参数，圆心点、半径线与方程标注；圆主题禁用三角形冒充）。
  注册表、校验器、脚本生成 prompt 已同步。
- 网页界面（FastAPI 单页，无前端构建）：输入知识点/学科/时长/画幅提交
  生成任务，后台线程跑现有流水线，任务状态轮询、成片在线播放、
  费用账本展示。默认只监听本机：

```powershell
. D:\Projects\EduVideoAgent\scripts\env.ps1
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
# 浏览器打开 http://127.0.0.1:8765
```

## 批5：ComfyUI 生图接入（只加功能，未真生图）

- `app/comfyui_client.py`：ComfyUI HTTP API 客户端（默认
  `http://127.0.0.1:8188`，可用 `COMFYUI_BASE_URL`/`--comfyui-url` 改）：
  健康检查（`/system_stats`）→ 提交 SDXL Turbo 文生图 workflow
  （提示词/负面提示词/宽高/步数/seed）→ 轮询 `/history` → 下载到
  `output/materials/` 并登记进批4素材库（描述=提示词，标签
  comfyui/generated）。`FakeComfyClient` 供测试/离线。
- 边界：真实生图须 tony 明确点头；服务未启动时只报错并给出手动启动
  命令，不擅自启动。`--comfyui-start` 显式开关才启动（默认关，隐藏
  窗口、只监听 127.0.0.1）。GPU 串行：生图持 `output/.gpu.lock`
  文件锁，8GB 显存不与 Manim/渲染并发（渲染侧尚未取锁，属已知缺口）。
- 分镜引用配图留后续；本批只生成+登记素材。SDXL Turbo 许可证未核验，
  商用前单独确认。

```powershell
# 需先手动启动 ComfyUI 且经 tony 同意真生图；--embedding fake 零成本登记
D:\Projects\EduVideoAgent\.venv\Scripts\python.exe -m app.cli --image-gen "clean flat illustration of a parabola, textbook style" --image-size 1024x576 --embedding fake
```
