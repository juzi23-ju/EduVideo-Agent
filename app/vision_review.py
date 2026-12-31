"""VLM frame review of finished videos (batch3, design 环节 B).

Extract one frame per scene with FFmpeg (local, zero cost), downscale,
send to Bailian qwen3-vl-flash via the OpenAI-compatible endpoint and
collect structured verdicts: overflow / garbled text / subtitle
occlusion / narration-picture consistency.

Budget: shared cumulative hard cap ledger (kind="vlm_review"); image
hash cache so re-reviewing the same frame never re-bills. API key only
from BAILIAN_API_KEY / DASHSCOPE_API_KEY env vars, never logged.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import subprocess
from pathlib import Path
from typing import Protocol

from .budget import BudgetExceeded, BudgetLedger  # noqa: F401  (re-export)

BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_VISION_MODEL = "qwen3-vl-flash"
MAX_IMAGE_WIDTH = 1280
MAX_OUTPUT_TOKENS = 500
# Conservative estimate (design doc: input ~0.15, output 1.5 CNY/M tokens
# at <=32K tier). Assume ~2000 input tokens per downscaled frame.
EST_INPUT_TOKENS = 2000
PRICE_INPUT_CNY_PER_M = 0.15
PRICE_OUTPUT_CNY_PER_M = 1.5
PROMPT_VERSION = "v1"

REVIEW_PROMPT = """你是教学视频质检员。检查这一帧画面，只输出 JSON，不要解释：
{{"pass": true/false, "issues": [{{"type": "overflow|garbled|subtitle_occlusion|mismatch|other", "detail": "中文说明"}}], "summary": "一句话结论"}}
检查项：1) 公式/文字是否溢出画面或被裁切；2) 是否有乱码或错字；
3) 字幕是否遮挡关键内容；4) 画面内容与讲稿是否一致。
讲稿：{say}
场景标题：{title}"""


def estimate_review_cost_cny() -> float:
    """Upper-bound estimate for one frame review call."""
    return (EST_INPUT_TOKENS * PRICE_INPUT_CNY_PER_M
            + MAX_OUTPUT_TOKENS * PRICE_OUTPUT_CNY_PER_M) / 1_000_000


class VisionError(RuntimeError):
    pass


class VisionProvider(Protocol):
    def judge_image(self, image_path: str, prompt: str,
                    schema: dict) -> dict: ...


class FakeVisionProvider:
    """Zero-cost test provider: every frame passes."""

    def judge_image(self, image_path: str, prompt: str,
                    schema: dict) -> dict:
        return {"pass": True, "issues": [], "summary": "fake provider"}


def parse_verdict(text: str) -> dict:
    """Parse model JSON verdict; unparseable counts as not-pass."""
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"pass": False,
                "issues": [{"type": "other",
                            "detail": f"unparseable verdict: {raw[:120]}"}],
                "summary": "verdict parse failed"}
    issues = data.get("issues") or []
    return {"pass": bool(data.get("pass")) and not issues,
            "issues": issues,
            "summary": str(data.get("summary") or "")}


def downscale_image(image_path: str | Path,
                    max_width: int = MAX_IMAGE_WIDTH) -> bytes:
    """Return JPEG bytes downscaled to max_width (keeps aspect)."""
    from PIL import Image
    with Image.open(image_path) as img:
        img = img.convert("RGB")
        if img.width > max_width:
            height = round(img.height * max_width / img.width)
            img = img.resize((max_width, height))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        return buf.getvalue()


class BailianVisionProvider:
    def __init__(self, cache_dir: str | Path, budget_cny: float = 1.0,
                 model: str = DEFAULT_VISION_MODEL,
                 ledger_path: str | Path | None = None,
                 chat_fn=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.model = model
        self.ledger = BudgetLedger(
            ledger_path or self.cache_dir.parent / "tts-usage.json",
            budget_cny)
        self._chat_fn = chat_fn  # injectable for tests: (messages)->(text, usage)

    def _call_api(self, messages: list[dict]) -> tuple[str, dict]:
        if self._chat_fn is not None:
            return self._chat_fn(messages)
        api_key = (os.environ.get("BAILIAN_API_KEY")
                   or os.environ.get("DASHSCOPE_API_KEY"))
        if not api_key:
            raise VisionError(
                "no API key in BAILIAN_API_KEY / DASHSCOPE_API_KEY env vars")
        import httpx
        resp = httpx.post(
            f"{BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": self.model, "messages": messages,
                  "temperature": 0.1, "max_tokens": MAX_OUTPUT_TOKENS,
                  "enable_thinking": False},
            timeout=120.0)
        if resp.status_code != 200:
            raise VisionError(
                f"Bailian VLM HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        return (data["choices"][0]["message"]["content"],
                data.get("usage") or {})

    def judge_image(self, image_path: str, prompt: str,
                    schema: dict | None = None) -> dict:
        jpeg = downscale_image(image_path)
        digest = hashlib.sha256(
            f"{self.model}|{PROMPT_VERSION}|{prompt}|".encode("utf-8")
            + jpeg).hexdigest()[:24]
        cache_file = self.cache_dir / f"vision_{digest}.json"
        if cache_file.exists():
            return json.loads(cache_file.read_text(encoding="utf-8"))
        self.ledger.check(estimate_review_cost_cny(), "vlm_review")
        b64 = base64.b64encode(jpeg).decode("ascii")
        messages = [{"role": "user", "content": [
            {"type": "image_url",
             "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            {"type": "text", "text": prompt}]}]
        text, usage = self._call_api(messages)
        verdict = parse_verdict(text)
        cost = (int(usage.get("prompt_tokens") or EST_INPUT_TOKENS)
                * PRICE_INPUT_CNY_PER_M
                + int(usage.get("completion_tokens") or MAX_OUTPUT_TOKENS)
                * PRICE_OUTPUT_CNY_PER_M) / 1_000_000
        self.ledger.record("vlm_review", self.model, cost,
                           image_sha256=digest[:16],
                           prompt_tokens=usage.get("prompt_tokens"),
                           completion_tokens=usage.get("completion_tokens"))
        cache_file.write_text(json.dumps(verdict, ensure_ascii=False,
                                         indent=2), encoding="utf-8")
        return verdict


def scene_frame_plan(scene_timings: list[dict]) -> list[dict]:
    """One frame per scene at its midpoint.

    scene_timings: [{scene_id, title, start, duration, say}] seconds.
    """
    plan = []
    for scene in scene_timings:
        start = float(scene["start"])
        duration = float(scene["duration"])
        plan.append({**scene, "frame_at": round(start + duration / 2, 3)})
    return plan


def extract_frames(video_path: str | Path, plan: list[dict],
                   out_dir: str | Path, ffmpeg: str | None = None,
                   runner=None) -> list[Path]:
    """FFmpeg-extract planned frames (local, zero cost)."""
    from .compose import _ffmpeg
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    run = runner or (lambda cmd: subprocess.run(
        cmd, check=True, capture_output=True))
    frames = []
    for item in plan:
        frame = out_dir / f"{item['scene_id']}.jpg"
        run([ffmpeg or _ffmpeg(), "-y", "-ss", f"{item['frame_at']:.3f}",
             "-i", str(video_path), "-frames:v", "1", "-q:v", "3",
             str(frame)])
        frames.append(frame)
    return frames


def review_video(video_path: str | Path, scene_timings: list[dict],
                 provider: VisionProvider, work_dir: str | Path,
                 ffmpeg: str | None = None, runner=None) -> dict:
    """Extract per-scene frames and judge each; write review-frames.json."""
    work_dir = Path(work_dir)
    plan = scene_frame_plan(scene_timings)
    frames = extract_frames(video_path, plan, work_dir / "review-frames",
                            ffmpeg=ffmpeg, runner=runner)
    results = []
    for item, frame in zip(plan, frames):
        prompt = REVIEW_PROMPT.format(say=item.get("say", ""),
                                      title=item.get("title", ""))
        verdict = provider.judge_image(str(frame), prompt, {})
        results.append({"scene_id": item["scene_id"],
                        "frame_at": item["frame_at"],
                        "frame": str(frame), **verdict})
    report = {"video": str(video_path),
              "pass": all(r["pass"] for r in results),
              "frames": results}
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "review-frames.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
