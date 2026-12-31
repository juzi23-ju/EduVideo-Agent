"""Bailian CosyVoice TTS provider (real voice, paid API).

Implements the TtsProvider shape from docs/model-services-design.md:
synthesize_sentence(text, voice) -> audio path; caller probes duration
with ffprobe. Default model cosyvoice-v3-flash supports system voices
(longxiaoxia_v3 etc.). cosyvoice-v3.5-flash/plus do NOT support system
voices (voice cloning/design only) and are kept as escalation options.

Hard budget gate: cumulative estimated cost (ledger JSON under output/,
not committed) must stay within budget_cny (tony approved 1 CNY for the
first test). Estimate: billing chars (CJK/non-ASCII = 2, else 1) at a
conservative 0.8 CNY per 10k billing chars; actual billing per console.
Per-sentence cache keyed by sha256(model|voice|text); cache hits are
free and never call the API.

API key is read from BAILIAN_API_KEY or DASHSCOPE_API_KEY environment
variables only. It is never printed, logged, or written to disk.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .textnorm import normalize_for_speech

DEFAULT_MODEL = "cosyvoice-v3-flash"
DEFAULT_VOICE = "longxiaoxia_v3"  # 龙小夏·沉稳权威女声，数学讲课选定
PRICE_CNY_PER_10K_CHARS = 0.8  # conservative estimate; actual per bill
WS_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/inference"  # Beijing


class BudgetExceeded(RuntimeError):
    pass


class TtsError(RuntimeError):
    pass


def billing_chars(text: str) -> int:
    return sum(2 if ord(ch) > 127 else 1 for ch in text)


def estimate_cost_cny(text: str) -> float:
    return billing_chars(text) * PRICE_CNY_PER_10K_CHARS / 10000.0


class BailianTtsProvider:
    def __init__(self, cache_dir: str | Path, budget_cny: float = 1.0,
                 model: str = DEFAULT_MODEL,
                 ledger_path: str | Path | None = None,
                 synthesize_fn=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.budget_cny = float(budget_cny)
        self.model = model
        self.ledger_path = Path(ledger_path) if ledger_path else (
            self.cache_dir.parent / "tts-usage.json")
        self._synthesize_fn = synthesize_fn  # injectable for tests

    # -- ledger ------------------------------------------------------
    def _load_ledger(self) -> dict:
        if self.ledger_path.exists():
            return json.loads(self.ledger_path.read_text(encoding="utf-8"))
        return {"budget_cny": self.budget_cny, "total_estimated_cny": 0.0,
                "entries": []}

    def total_estimated_cny(self) -> float:
        return float(self._load_ledger().get("total_estimated_cny", 0.0))

    def _record(self, text: str, voice: str, cost: float) -> None:
        ledger = self._load_ledger()
        ledger["budget_cny"] = self.budget_cny
        ledger["entries"].append({
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "model": self.model, "voice": voice,
            "billing_chars": billing_chars(text),
            "estimated_cny": round(cost, 6),
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
        })
        ledger["total_estimated_cny"] = round(
            sum(e["estimated_cny"] for e in ledger["entries"]), 6)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(
            json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    # -- synthesis ---------------------------------------------------
    def _cache_path(self, text: str, voice: str) -> Path:
        key = hashlib.sha256(
            f"{self.model}|{voice}|{text}".encode("utf-8")).hexdigest()[:24]
        return self.cache_dir / f"tts_{key}.mp3"

    def _call_api(self, text: str, voice: str) -> bytes:
        if self._synthesize_fn is not None:
            return self._synthesize_fn(text, voice)
        api_key = os.environ.get("BAILIAN_API_KEY") or os.environ.get(
            "DASHSCOPE_API_KEY")
        if not api_key:
            raise TtsError(
                "no API key in BAILIAN_API_KEY / DASHSCOPE_API_KEY env vars")
        import dashscope
        from dashscope.audio.tts_v2 import AudioFormat, SpeechSynthesizer
        dashscope.api_key = api_key
        dashscope.base_websocket_api_url = WS_URL
        synthesizer = SpeechSynthesizer(
            model=self.model, voice=voice,
            format=AudioFormat.MP3_24000HZ_MONO_256KBPS)
        audio = synthesizer.call(text)
        if not audio:
            raise TtsError(
                f"CosyVoice returned no audio (model={self.model}, "
                f"voice={voice}); check voice/model availability")
        return audio

    def synthesize_sentence(self, text: str, voice: str = DEFAULT_VOICE) -> str:
        # Speak normalized text (digits/symbols -> Chinese reading);
        # subtitles keep the original say text (handled by caller).
        text = normalize_for_speech(text)
        out = self._cache_path(text, voice)
        if out.exists() and out.stat().st_size > 0:
            return str(out)  # cache hit: no API call, no charge
        cost = estimate_cost_cny(text)
        total = self.total_estimated_cny()
        if total + cost > self.budget_cny:
            raise BudgetExceeded(
                f"TTS budget gate: cumulative estimated {total:.4f} + "
                f"{cost:.4f} CNY would exceed cap {self.budget_cny:.2f} CNY; "
                "refusing to call API")
        audio = self._call_api(text, voice)
        out.write_bytes(audio)
        self._record(text, voice, cost)
        return str(out)
