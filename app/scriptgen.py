"""Script generation: knowledge topic -> storyboard JSON via Bailian LLM.

Calls the Bailian OpenAI-compatible endpoint with a cheap model
(qwen-flash by default). The generated storyboard must pass the existing
storyboard validator and KaTeX formula validation; validation errors are
fed back to the model for up to 2 retries.

Budget: shares the cumulative 1 CNY hard cap ledger with TTS
(output/tts-usage.json, entries gain a "kind" field; old TTS entries
without kind still count). Cost estimate is conservative: input
0.3 CNY / 1M tokens, output 3.0 CNY / 1M tokens (about 2x the listed
qwen-flash price); actual billing per console. The gate refuses before
calling when the estimated upper bound would exceed the cap.

Results are cached by topic hash under output/generated/cache/;
a cache hit never calls the API and is never charged.

API key from BAILIAN_API_KEY / DASHSCOPE_API_KEY env vars only.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .storyboard import StoryboardError, parse_storyboard
from .tts_bailian import BudgetExceeded

BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_LLM_MODEL = "qwen-flash"
PRICE_INPUT_CNY_PER_1M = 0.3   # conservative estimate (~2x listed price)
PRICE_OUTPUT_CNY_PER_1M = 3.0  # conservative estimate; actual per bill
MAX_OUTPUT_TOKENS = 4000
MAX_RETRIES = 2

FEW_SHOT = {
    "title": "一元二次方程求根公式推导",
    "width": 1920, "height": 1080, "fps": 30,
    "scenes": [
        {"scene_id": "s01", "route": "html", "template": "title",
         "title": "一元二次方程求根公式", "subtitle": "用配方法一步一步推导出来",
         "kicker": "数学推导",
         "steps": [
             {"say": "大家好，今天我们一起来推导一元二次方程的求根公式。"},
             {"say": "其实不用死记硬背，用配方法一步一步算就能推导出来。"}]},
        {"scene_id": "s02", "route": "html", "template": "formula_steps",
         "title": "配方法推导",
         "steps": [
             {"latex": "ax^2 + bx + c = 0 \\quad (a \\ne 0)",
              "say": "先写出一般式，a、b、c 是常数，其中 a 不能等于零。"},
             {"latex": "x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}",
              "say": "整理之后，求根公式就完整地推导出来了。"}]},
        {"scene_id": "s03", "route": "html", "template": "conclusion",
         "title": "记住判别式",
         "steps": [
             {"latex": "\\Delta = b^2 - 4ac",
              "text": "判别式大于零：两个不相等的实数根；小于零：没有实数根。",
              "say": "根号里面的式子叫做判别式，它决定了实数根的个数。"}]},
    ],
}

SYSTEM_PROMPT = """你是一名教育短视频编剧，为程序化渲染流水线生成 storyboard JSON。
只输出一个 JSON 对象，不要解释、不要 markdown 代码块。

Schema：
{"title": str, "width": 1920, "height": 1080, "fps": 30, "scenes": [
  {"scene_id": "s01", "route": "html"|"manim", "template": str, "title": str,
   "subtitle": str(仅 title 模板), "kicker": str(仅 title 模板，如"数学推导"),
   "steps": [{"latex": str(可选), "text": str(可选), "say": str}]}
]}

硬约束：
- HTML 模板只有 title、formula_steps、conclusion；Manim 模板只有 parabola（抛物线图形）和 vt_graph（v-t 图像）。主题与这两个图形不匹配时全部用 HTML，绝不编造模板名。
- 结构：title 开场 -> formula_steps 推导（4-6 步）-> 可选 manim 图形 -> conclusion 收尾。总步数 10-14 步，每步 say 一句话、口语化、适合朗读，总时长约 70-90 秒（say 总字数约 350-500 字）。
- latex 字段是 KaTeX 支持的 LaTeX，不带 $ 定界符；formula_steps 每步必须有 latex；conclusion 每步给 latex + text（屏幕文字）+ say。
- say 是可朗读文本：数字和公式转中文读法（如"二分之一 a t 平方""q 的 n 次方"），不要出现 LaTeX 命令、不要出现 $。
- 推导必须数学正确、步骤连贯，每步只推进一小步；涉及分母/根号/对数时写明成立条件（如 q 不等于 1）。
- scene_id 从 s01 递增且唯一；每幕 title 简短。
"""


class ScriptGenError(RuntimeError):
    pass


def estimate_llm_cost_cny(prompt_tokens: int, output_tokens: int) -> float:
    return (prompt_tokens * PRICE_INPUT_CNY_PER_1M
            + output_tokens * PRICE_OUTPUT_CNY_PER_1M) / 1_000_000.0


def _approx_tokens(text: str) -> int:
    # Rough upper bound: CJK ~1 token/char, ASCII ~1 token/3 chars.
    return sum(1 if ord(ch) > 127 else 0.34 for ch in text) + 16


class ScriptGenerator:
    def __init__(self, cache_dir: str | Path, budget_cny: float = 1.0,
                 model: str = DEFAULT_LLM_MODEL,
                 ledger_path: str | Path | None = None,
                 chat_fn=None, latex_validator=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.budget_cny = float(budget_cny)
        self.model = model
        self.ledger_path = Path(ledger_path) if ledger_path else (
            self.cache_dir.parent / "tts-usage.json")
        self._chat_fn = chat_fn  # injectable: (messages) -> (text, usage dict)
        self._latex_validator = latex_validator  # injectable: (list[str]) -> None

    # -- ledger (shared with TTS) ------------------------------------
    def _load_ledger(self) -> dict:
        if self.ledger_path.exists():
            return json.loads(self.ledger_path.read_text(encoding="utf-8"))
        return {"budget_cny": self.budget_cny, "total_estimated_cny": 0.0,
                "entries": []}

    def total_estimated_cny(self) -> float:
        return float(self._load_ledger().get("total_estimated_cny", 0.0))

    def _record(self, topic: str, usage: dict, cost: float) -> None:
        ledger = self._load_ledger()
        ledger["budget_cny"] = self.budget_cny
        ledger["entries"].append({
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "kind": "llm_scriptgen", "model": self.model,
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "estimated_cny": round(cost, 6),
            "topic_sha256": hashlib.sha256(topic.encode("utf-8")).hexdigest()[:16],
        })
        ledger["total_estimated_cny"] = round(
            sum(e["estimated_cny"] for e in ledger["entries"]), 6)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(
            json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    # -- API ----------------------------------------------------------
    def _call_api(self, messages: list[dict]) -> tuple[str, dict]:
        if self._chat_fn is not None:
            return self._chat_fn(messages)
        api_key = os.environ.get("BAILIAN_API_KEY") or os.environ.get(
            "DASHSCOPE_API_KEY")
        if not api_key:
            raise ScriptGenError(
                "no API key in BAILIAN_API_KEY / DASHSCOPE_API_KEY env vars")
        import httpx
        resp = httpx.post(
            f"{BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": self.model, "messages": messages,
                  "temperature": 0.3, "max_tokens": MAX_OUTPUT_TOKENS,
                  "enable_thinking": False},
            timeout=120.0)
        if resp.status_code != 200:
            raise ScriptGenError(
                f"Bailian LLM HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return text, data.get("usage") or {}

    def _validate(self, raw_text: str) -> dict:
        text = raw_text.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:]
            text = text.strip()
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise StoryboardError(f"output is not valid JSON: {exc}") from exc
        board = parse_storyboard(raw)
        latex = [s.latex for sc in board.scenes for s in sc.steps if s.latex]
        if self._latex_validator is not None:
            self._latex_validator(latex)
        else:
            from .render_html import HtmlRenderer
            with HtmlRenderer(board.width, board.height) as renderer:
                renderer.validate(latex)
        return raw

    # -- main ---------------------------------------------------------
    def generate(self, topic: str, subject: str | None = None,
                 duration_seconds: int = 80) -> tuple[dict, dict]:
        """Return (storyboard dict, info). Cache hit never calls the API."""
        key = hashlib.sha256(
            f"{self.model}|{topic}|{subject or ''}|{duration_seconds}"
            .encode("utf-8")).hexdigest()[:24]
        cache_path = self.cache_dir / f"script_{key}.json"
        if cache_path.exists():
            return (json.loads(cache_path.read_text(encoding="utf-8")),
                    {"cached": True, "retries": 0, "estimated_cny": 0.0,
                     "model": self.model})

        user = (f"知识点主题：{topic}\n"
                + (f"学科：{subject}\n" if subject else "")
                + f"目标时长：约 {duration_seconds} 秒。\n"
                "参考示例（结构与风格照此，内容换成新主题）：\n"
                + json.dumps(FEW_SHOT, ensure_ascii=False))
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user}]

        retries = 0
        total_cost = 0.0
        last_raw = ""
        while True:
            prompt_est = sum(_approx_tokens(m["content"]) for m in messages)
            upper = estimate_llm_cost_cny(int(prompt_est), MAX_OUTPUT_TOKENS)
            total = self.total_estimated_cny()
            if total + upper > self.budget_cny:
                raise BudgetExceeded(
                    f"scriptgen budget gate: cumulative estimated {total:.4f} "
                    f"+ upper bound {upper:.4f} CNY would exceed cap "
                    f"{self.budget_cny:.2f} CNY; refusing to call API")
            text, usage = self._call_api(messages)
            last_raw = text
            cost = estimate_llm_cost_cny(
                int(usage.get("prompt_tokens") or prompt_est),
                int(usage.get("completion_tokens") or _approx_tokens(text)))
            total_cost += cost
            self._record(topic, usage, cost)
            try:
                raw = self._validate(text)
                break
            except Exception as exc:  # storyboard / KaTeX / JSON errors
                if retries >= MAX_RETRIES:
                    fail_path = self.cache_dir / f"script_{key}.failed.txt"
                    fail_path.write_text(last_raw, encoding="utf-8")
                    raise ScriptGenError(
                        f"generated storyboard failed validation after "
                        f"{retries} retries: {exc}; raw output kept at "
                        f"{fail_path}") from exc
                retries += 1
                messages = messages + [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content":
                     f"上面的 JSON 不合格，错误：{exc}\n"
                     "请修正后重新只输出完整 JSON 对象。"}]
        cache_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2),
                              encoding="utf-8")
        return raw, {"cached": False, "retries": retries,
                     "estimated_cny": round(total_cost, 6),
                     "model": self.model}
