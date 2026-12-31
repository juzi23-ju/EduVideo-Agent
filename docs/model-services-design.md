# 模型服务设计：CLIP / VLM / ASR / TTS 百炼平替

- 决策日期：2026-12-31（tony 拍板）
- 状态：TTS 已实现并首测（2026-12-31，预算上限 1 元）；其余三类仍为设计
- 适用范围：EduVideo Agent 中一切「图文向量匹配」「看图判断」「语音转文字」与「语音合成配音」能力

## 1. 决策

本地**不安装** CLIP、本地 VLM、本地 ASR/TTS、独立 PyTorch 环境（`.venv-ml` 不建）。
四类能力全部走阿里云百炼（DashScope）在线 API，理由：

1. tony 已有百炼账号与通道，无需新注册境外服务；
2. 不占 RTX 4060 的 8GB 显存，不与 ComfyUI 抢资源；
3. 按量付费在当前用量下是「元」级成本，远低于本地维护成本；
4. 接口层抽象后，将来换本地模型不改业务代码（见第 7 节）。

| 能力 | 原本地方案 | 百炼平替 | 单价（2026-12-31 核，北京地域） |
|---|---|---|---|
| 图文向量匹配（CLIP 的活） | OpenCLIP ViT-B/32 + 独立 torch 环境 | `qwen3.7-text-embedding-flash` | 文本 0.7 元/百万 token，图片/视频 1.8 元/百万 token；100 万 token 免费额度（90 天） |
| 看图判断（VLM 的活） | 本地 2B–3B 量化 VLM | `qwen3-vl-plus`（默认） | 输入约 0.15 元/百万，输出 1.5 元/百万（≤32K 档） |
| 难例复核 | 同上 | `qwen3-vl-plus`（升级档） | 输入 1 元/百万，输出 10 元/百万（≤32K 档） |
| 语音转文字（ASR 的活） | faster-whisper / SenseVoiceSmall 本地模型 | `paraformer-v2`（默认，录音文件识别） | 0.00008 元/秒（约 0.288 元/小时）；每月 10 小时免费额度 |
| ASR 难例升级 | 同上 | `qwen3-asr-flash` 或 `fun-asr` | 0.00022 元/秒（约 0.79 元/小时）；10 小时免费额度（90 天） |
| 语音合成配音（TTS 的活） | Piper / Kokoro / CosyVoice 本地模型 | `cosyvoice-v3-flash`（默认，系统音色）；`qwen3-tts-flash` 同价备选 | 0.8 元/万字符；免费额度 1 万字符（汉字计 2 字符，约合 5000 汉字） |
| TTS 升级档 | 同上 | `cosyvoice-v3.5-flash` / `cosyvoice-v3.5-plus` | 0.8 / 1.5 元/万字符；**不支持系统音色**，仅声音复刻/声音设计，留作复刻升级 |

价格是核对日口径，调用前以百炼控制台实时价为准；模型 ID 全部走配置，
不写死在业务代码里（模型会退役/改名，换 ID 只改 `.env`）。

成本量级（估算，非承诺）：

- 向量：1000 张图约 100 万图片 token 量级，约 2 元以内；
- 视觉判断：一张图约 1200 输入 + 300 输出 token，
  flash 约 0.0006 元/张（千张不到 1 元），plus 约 0.004 元/张（千张约 4 元）；
- 语音转文字：10 分钟音频 paraformer 约 0.05 元、qwen3-asr 约 0.13 元，
  每月 10 小时免费额度内实际花费为 0。实时 ASR 更贵，离线剪辑不用；
- 配音合成：10 分钟脚本约 2500–3000 汉字，flash 档约 0.4–0.5 元/条。

## 2. 四个能力分工（不要混用）

### 环节 A：向量匹配（EmbeddingProvider）

干什么：把文本、图片、视频帧变成同一空间的向量，做相似度排序。
典型用途：

- 给一句文案从素材库里挑最配的图；
- 视频帧去重 / 关键帧筛选（相邻帧向量太像就丢）；
- 按文字检索已有素材、给素材自动打标聚类。

它只输出向量和分数，不做解释。批量、便宜、结果可缓存。

### 环节 B：视觉判断（VisionProvider）

> 实现状态（批3，2026-12-31）：`app/vision_review.py` 已落地——按场景抽帧、
> 缩图、`qwen3-vl-plus` 结构化审图、图片哈希缓存、共享预算账本、CLI `--review`
> 默认关；仅 mock 测试，真调用待统一验证。

干什么：看图并输出结构化结论（JSON），回答「是不是 / 合不合格 / 哪里错」。
典型用途：

- 审生成图：画的是不是目标概念、文字有没有乱码、构图是否合格；
- 审 Manim/HTML 帧：元素重叠、溢出、遮挡检查；
- 给图片写说明、提取图中公式/文字（OCR 类任务）。

它贵于向量（尤其输出 token），只对环节 A 筛剩的少量候选调用，
不拿它做批量排序。默认 flash，flash 判不准或置信低时才升级 plus 复核，
升级比例要打日志，防止成本悄悄漂移。

组合方式：**A 先粗筛（便宜、批量）→ B 再精判（少量、结构化）→ 结果缓存**。
这是本项目一切「选图/审图」流程的默认形状。

### 环节 C：语音转文字（AsrProvider）

> 实现状态（批3，2026-12-31）：`app/asr_bailian.py` 已落地。注意本地文件路径
> 与设计初稿不同：`paraformer-v2` 文件转写 API 只收公网 URL，本地文件改走
> SDK 流式识别 `paraformer-realtime-v2`（FFmpeg 解码 16k 单声道分片喂帧，
> 句级 begin/end 毫秒时间戳）；`transcribe_url()` 保留 paraformer-v2 路径。
> 音频哈希缓存、按秒估算进共享账本、CLI `--asr`；仅 mock 测试，真调用待统一验证。

干什么：把音频转成带时间戳的文本分句，供字幕生成与脚本标记。
典型用途：

- 真人口播素材转字幕；
- 空镜/现成素材的人声标注与内容检索；
- 已有教学视频做脚本内容标记（对应智能剪辑方向）。

重要边界：**自生成脚本 + TTS 配音的视频不需要 ASR**——字幕时间轴用
脚本分句与配音时长直接对齐，更准且免费。ASR 只处理「声音先于文本存在」
的素材，不许拿它给自产配音再转一遍字幕。
输出必须带句级（尽量字级）起止时间；实现时先核对所选模型的时间戳粒度，
拿不到可靠时间戳的结果只能作内容标注、不能直接作字幕轨。

### 环节 D：语音合成配音（TtsProvider）

干什么：把脚本逐句合成配音，是每条自产视频的必经环节。
设计要点：

- **按句合成**：一句一个音频文件，ffprobe 实测每句时长，
  字幕时间轴 = 分句文本 + 累计时长，天然精确，不依赖模型时间戳；
- **按句缓存**：缓存键 = SHA256(句子文本) + 模型 ID + 音色 + 语速等参数；
  脚本改一句只重合成那一句，其余命中缓存零费用；
- **文本预处理**：数字、公式、缩略词先转成可读文本（如 `x^2` →「x 的平方」），
  预处理规则单独成模块并配单元测试，多音字用词典标注；
- **音色**：默认用官方音色，选定后固定进配置保证全系列一致；
  声音复刻只许用 tony 本人或已获明确授权的声音，禁止克隆他人声音；
- edge-tts（微软非官方接口）只作原型期临时音色，不作正式依赖；
  Piper（本地 63MB 中文模型）作离线回退，音色机械、多音字易错，
  回退时汇报须标注。

## 3. 接口设计（业务代码只依赖接口）

```python
# app/providers/base.py（实现时创建）
from typing import Protocol

class EmbeddingProvider(Protocol):
    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...
    def embed_images(self, image_paths: list[str]) -> list[list[float]]: ...

class VisionProvider(Protocol):
    def judge_image(self, image_path: str, prompt: str,
                    schema: dict) -> dict: ...  # 返回符合 schema 的 JSON

class AsrProvider(Protocol):
    def transcribe(self, audio_path: str) -> list[dict]: ...
    # 每项: {"start_ms": int, "end_ms": int, "text": str}

class TtsProvider(Protocol):
    def synthesize_sentence(self, text: str, voice: str) -> str: ...
    # 返回音频文件路径；时长由调用方 ffprobe 实测
```

- 实现一：`BailianEmbeddingProvider` / `BailianVisionProvider` / `BailianAsrProvider` /
  `BailianTtsProvider`（本期）；
- 实现二：`FakeProvider`（测试用，返回固定向量/固定 JSON，零费用，
  CI 与冒烟默认用它，真实 API 只在手动验收时开）；
- 实现三（将来可选）：`LocalClipProvider`（本地 OpenCLIP）、`LocalAsrProvider`
  （SenseVoiceSmall / sherpa-onnx Paraformer，避开 FunASR 的 PyTorch 重依赖）、
  `LocalTtsProvider`（Piper）。

业务代码禁止直接 import dashscope 或拼 HTTP 请求；
所有模型调用必须经过 Provider + 第 5 节的预算闸。

## 4. 配置（.env，密钥不进仓库）

```ini
# 模型服务：百炼平替（默认关闭收费调用）
MODEL_PROVIDER=bailian
DASHSCOPE_API_KEY=            # 只放本机 .env 或系统环境变量，禁止提交
EMBEDDING_MODEL=qwen3.7-text-embedding-flash
VISION_MODEL=qwen3-vl-plus
VISION_MODEL_ESCALATION=qwen3-vl-plus
ASR_MODEL=paraformer-v2
ASR_MODEL_ESCALATION=qwen3-asr-flash
TTS_MODEL=cosyvoice-v3-flash
TTS_MODEL_ESCALATION=cosyvoice-v3.5-plus  # 仅复刻/设计音色，无系统音色
TTS_VOICE=longxiaoxia_v3  # 龙小夏·沉稳权威女声（2026-12-31 选定）
MAX_JOB_BUDGET=0              # 元；0 = 禁止一切收费调用，tony 设上限后才放行
DAILY_BUDGET_CNY=0            # 元/天；0 = 禁止
```

- 密钥来源：优先读 `DASHSCOPE_API_KEY`；是否复用 Juzi 上已有的
  `BAILIAN_API_KEY`（小C/小D 通道）由 tony 决定，代码不默认偷用；
- `.env` 已在 `.gitignore` 内；日志与报告禁止打印密钥，哪怕是片段。

## 5. 预算闸（先于一切真实调用）

每次真实调用前必须依次通过，任一不过直接报错、不发请求：

1. `MAX_JOB_BUDGET > 0` 且本任务累计预估费用 + 本次预估 ≤ 上限；
2. 当日累计实际费用 + 本次预估 ≤ `DAILY_BUDGET_CNY`；
3. 预估方法：图片按张数 × 单图 token 估算 × 配置单价；
   音频按 ffprobe 实测时长（秒）× 配置单价；TTS 按计费字符数
   （汉字计 2、其他计 1）× 配置单价，缓存命中的句子不计。单价写在配置里并标注
   核对日期，过期（>90 天）时提醒重新核价；免费额度不计入预估抵扣，
   按全价过闸，实际扣费以账单为准；
4. 调用后把实际 token 用量与费用写入 SQLite `model_usage` 表
   （时间、模型、输入/输出 token、费用、任务 ID、缓存命中与否），
   任务结束在汇报里给出实际花费，不许只报「调用成功」。

默认双预算为 0，即**开箱不花钱**；第一次真实调用前 tony 定上限
（建议首测上限 1 元），跑通后按实测单价再放大。

## 6. 省钱与可靠性细则

- **图片预处理**：发送前等比缩到长边 ≤1024px、转 JPEG（质量 85），
  原图不动；审文字细节的任务可放宽到 1536px 并在日志标注。
- **缓存**：SQLite 表 `model_cache`，键 = SHA256(图片字节) + 模型 ID +
  prompt 哈希；命中直接返回，不重复付费。向量缓存同理（键含维度配置）。
  ASR 缓存键 = SHA256(音频字节) + 模型 ID，转写结果整表缓存；
  TTS 按句缓存（见环节 D），音频文件存 D 盘项目目录。
- **批量**：向量接口按批发送（单批张数以官方限制为准，实现时核对）；
  视觉判断可并发但上限 4，避免限流与费用失控。
- **重试**：只对网络错误/429/5xx 重试，最多 2 次、指数退避；
  4xx 参数错误不重试。重试次数计入日志，费用按实际成功调用计。
- **超时**：单请求 60 秒；批量任务给总时限，超时保留已完成结果可续跑。
- **降级**：API 不可用时任务标记「视觉环节未验证」继续产出草稿，
  不许把没审过的图说成审过；汇报里如实标注。
- **隐私**：图片与音频会上传阿里云。含个人信息、未公开素材的图片/
  录音默认不发，需 tony 逐批确认；普通教学素材/生成图可发。

## 7. 将来换本地的触发条件

满足任一再评估本地化，且只换 Provider 实现、不动业务：

- 向量调用量长期 > 5000 万图片 token/月（在线费用开始显著）；
- 素材含敏感内容不能上传；
- 需要完全离线演示；
- 百炼对应模型退役且无合适替代。

本地化顺序：先 CLIP、ASR 与 TTS（体积小、CPU 可跑、收益最大；ASR 本地
SenseVoiceSmall 约 234M 参数、CPU 可实时，TTS 本地 Piper 中文模型约 63MB），VLM 最后
（8GB 显存与 ComfyUI 冲突，收益最小）。换之前先用同一批样本
对在线/本地做质量对照，不凭感觉切换。

## 8. 验收方式（实现时）

1. FakeProvider 单元测试：接口、缓存命中、预算闸拦截（预算 0 时零请求）；
2. 真实小样本：tony 定上限（建议 1 元）后，10 张图向量排序 +
   5 张图视觉判断 + 1 分钟音频转写 + 5 句配音合成，核对返回结构、
   时间戳粒度、逐句时长、实际 token/秒数/字符数与费用落账；
3. 费用对账：`model_usage` 合计与百炼控制台账单量级一致；
4. 断网/错密钥时降级路径正确报错、不假装成功。

## 9. 未决事项

- 第一次真实调用的预算上限（等 tony 定）；
- 是否复用已有 `BAILIAN_API_KEY` 还是为本项目单独建 Key（建议单独建，
  账单可分、泄露可单独吊销）；
- TTS 默认音色选哪个（首测时试听 2–3 个官方音色后由 tony 定）。


## 8. TTS 实现记录（2026-12-31）

- 纠正：`cosyvoice-v3.5-flash/plus` 不支持系统音色，只能声音复刻/设计；
  系统音色默认改 `cosyvoice-v3-flash`，v3.5 留作复刻升级。
- 实现：`app/tts_bailian.py`（dashscope SDK SpeechSynthesizer，北京地域
  WebSocket），接口同 FakeTTS；按句缓存、预算闸硬上限（首测 1 元）、
  累计估算记账 `output/tts-usage.json`（不入库）。估算按汉字=2 字符、
  0.8 元/万字符保守计，实际以账单为准。
- 选定音色：`longxiaoxia_v3`（龙小夏·沉稳权威女声），清晰沉稳不抢戏，
  适合数学讲课；试听三段留档 `output/voice-audition/`。
- 密钥从环境变量 `BAILIAN_API_KEY`/`DASHSCOPE_API_KEY` 读取，不落盘。

## 脚本生成（LLM，2026-12-31 已实现）

- 接口：百炼 OpenAI 兼容 `https://dashscope.aliyuncs.com/compatible-mode/v1`，
  httpx 直连无新 SDK；默认模型 `qwen-flash`（便宜档），`--llm-model` 可换。
- Prompt 喂真实约束：分镜 schema、HTML 模板 title/formula_steps/conclusion、
  Manim 仅 parabola/vt_graph（不匹配只用 HTML、禁止编造）、latex 无 $ 定界符、
  say 可朗读文本、70-90 秒目标，附精简 few-shot 分镜。
- 生成后过 storyboard 校验器 + KaTeX 公式校验，错误回喂重试 ≤2 次，
  仍失败保留原始输出在 `output/generated/cache/*.failed.txt`。
- 预算与 TTS 共用 `output/tts-usage.json` 累计 1 元硬上限（条目带 kind 区分，
  旧 TTS 条目兼容计数）；LLM 估算口径输入 0.3 元/百万 token、输出 3 元/百万
  （保守约 2 倍公示价，实际以账单为准），超限调用前拒绝；主题哈希缓存。
- 首例「等比数列求和公式推导」：0 重试一次过，推导数学正确（含 q≠1 与
  q=1 特殊情况），LLM 估算 0.0022 元；成片 52.5 秒，短于 80 秒目标，
  时长控制是已知短板。

## ComfyUI 生图（批5，本地可选素材补充）

- 定位：可选配图来源，不是流水线必需环节；公式/图形仍走
  KaTeX/Manim 程序化渲染，生图只补插图类素材。
- 实现 `app/comfyui_client.py`：HTTP API 客户端，SDXL Turbo
  checkpoint（Juzi 现有 `sd_xl_turbo_1.0_fp16.safetensors`，未下载
  新模型），workflow 参数化（提示词/负面/宽高/步数/seed），轮询
  history、下载到 `output/materials/`、登记素材库。
- 安全边界：真实生图须 tony 明确点头（此前只验证 API 可达、未生图）；
  默认不自动启动服务，未启动时报错给手动命令；`--comfyui-start`
  显式启动也只监听 127.0.0.1、隐藏窗口。GPU 任务串行（文件锁），
  不与 Manim/渲染并发抢 8GB 显存。
- 费用：本地生图零 API 费用；素材登记的向量化若走百炼则进共享
  账本，`--embedding fake` 可零成本。模型许可证未核验，商用前确认。
- 未做：分镜场景引用配图、图生图/局部重绘、批量生成队列。

> 2026-12-31 统一验证实查：百炼兼容接口模型清单无 qwen3-vl-flash 与 qwen3-vl-embedding，默认已改 qwen3-vl-plus（审图）与 qwen3.7-text-embedding-flash（文本向量，素材描述检索）；图文多模态向量待官方模型可用后再接。
