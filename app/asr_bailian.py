"""Bailian ASR provider (batch3, design 环节 C).

Boundary (design doc): self-produced script + TTS narration does NOT
need ASR -- subtitle timing comes from sentence durations. ASR is for
audio that exists before text: real human narration, existing material
labelling, script marking of finished videos.

Local-file path, honestly: the file-transcription API
(paraformer-v2, dashscope Transcription.async_call) only accepts
public file URLs, not local paths. For local files this provider uses
the SDK streaming Recognition API (paraformer-realtime-v2): decode to
16kHz mono PCM with FFmpeg and feed frames, collecting sentence-end
results with begin_time/end_time in ms. transcribe_url() keeps the
paraformer-v2 file-URL path for material already hosted publicly.

Budget: shared cumulative hard cap ledger (kind="asr"), estimated by
audio seconds; audio-hash cache. Key only from env vars, never logged.
Not yet exercised against the live API (batch3 = implementation +
mock tests; real call happens at unified verification).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

from .budget import BudgetExceeded, BudgetLedger  # noqa: F401
from .subtitles import _ts

DEFAULT_ASR_MODEL = "paraformer-realtime-v2"   # local-file streaming
FILE_ASR_MODEL = "paraformer-v2"               # public-URL file API
# Conservative per-second estimate (design: paraformer file ~0.00008/s,
# qwen3-asr/fun-asr ~0.00022/s, realtime higher). Actual per bill.
PRICE_CNY_PER_SECOND = 0.0003
SAMPLE_RATE = 16000
FRAME_BYTES = 3200  # 100ms of 16kHz 16-bit mono PCM


class AsrError(RuntimeError):
    pass


class AsrProvider(Protocol):
    def transcribe(self, audio_path: str) -> list[dict]: ...
    # each: {"start_ms": int, "end_ms": int, "text": str}


class FakeAsrProvider:
    def __init__(self, sentences: list[dict] | None = None):
        self.sentences = sentences or [
            {"start_ms": 0, "end_ms": 1000, "text": "假转写"}]

    def transcribe(self, audio_path: str) -> list[dict]:
        return [dict(s) for s in self.sentences]


def parse_sentence(raw: dict) -> dict | None:
    """Normalize one SDK sentence dict; None for partial/empty results."""
    text = (raw.get("text") or "").strip()
    if not text:
        return None
    begin = raw.get("begin_time")
    end = raw.get("end_time")
    if begin is None or end is None:
        return None  # partial result without final timestamps
    row = {"start_ms": int(begin), "end_ms": int(end), "text": text}
    words = []
    last = row["start_ms"]
    if not isinstance(raw.get("words"), list):
        return row
    for word in raw["words"]:
        if not isinstance(word, dict):
            break
        a, b = word.get("begin_time"), word.get("end_time")
        token = word.get("text") or word.get("word")
        if (type(a) is not int or type(b) is not int or not last <= a < b <= row["end_ms"]
                or not isinstance(token, str) or not token.strip()):
            break
        words.append(dict(start_ms=a, end_ms=b, text=token + str(word.get("punctuation") or "")))
        last = b
    else:
        if words:
            row["words"] = words
    return row


def parse_sentences(raw_list: list[dict]) -> list[dict]:
    out = [s for s in (parse_sentence(r) for r in raw_list) if s]
    return sorted(out, key=lambda s: s["start_ms"])


def sentences_to_srt(sentences: list[dict]) -> str:
    lines: list[str] = []
    for i, s in enumerate(sentences, start=1):
        lines += [str(i),
                  f"{_ts(s['start_ms'] / 1000)} --> {_ts(s['end_ms'] / 1000)}",
                  s["text"], ""]
    return "\n".join(lines)


def estimate_asr_cost_cny(seconds: float) -> float:
    return max(seconds, 0.0) * PRICE_CNY_PER_SECOND


class BailianAsrProvider:
    def __init__(self, cache_dir: str | Path, budget_cny: float = 1.0,
                 model: str = DEFAULT_ASR_MODEL,
                 ledger_path: str | Path | None = None,
                 recognize_fn=None, duration_fn=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.model = model
        self.ledger = BudgetLedger(
            ledger_path or self.cache_dir.parent / "tts-usage.json",
            budget_cny)
        self._recognize_fn = recognize_fn  # tests: (pcm_path)->raw sentences
        self._duration_fn = duration_fn    # tests: (path)->seconds

    # -- helpers ------------------------------------------------------
    def _duration(self, audio_path: Path) -> float:
        if self._duration_fn is not None:
            return float(self._duration_fn(audio_path))
        from .compose import probe_duration
        return probe_duration(audio_path)

    def _cache_file(self, audio_path: Path) -> Path:
        digest = hashlib.sha256(
            f"{self.model}|".encode("utf-8")
            + audio_path.read_bytes()).hexdigest()[:24]
        return self.cache_dir / f"asr_{digest}.json"

    def _api_key(self) -> str:
        key = (os.environ.get("BAILIAN_API_KEY")
               or os.environ.get("DASHSCOPE_API_KEY"))
        if not key:
            raise AsrError(
                "no API key in BAILIAN_API_KEY / DASHSCOPE_API_KEY env vars")
        return key

    def _decode_pcm(self, audio_path: Path, tmp_dir: Path) -> Path:
        from .compose import _ffmpeg
        pcm = tmp_dir / "audio-16k-mono.pcm"
        subprocess.run(
            [_ffmpeg(), "-y", "-i", str(audio_path), "-ac", "1",
             "-ar", str(SAMPLE_RATE), "-f", "s16le", str(pcm)],
            check=True, capture_output=True, timeout=180)
        return pcm

    def _recognize_streaming(self, pcm_path: Path) -> list[dict]:
        if self._recognize_fn is not None:
            return self._recognize_fn(pcm_path)
        import dashscope
        from dashscope.audio.asr import Recognition, RecognitionCallback
        dashscope.api_key = self._api_key()
        collected: list[dict] = []
        errors: list[str] = []

        class _Callback(RecognitionCallback):
            def on_event(self, result):
                sentence = result.get_sentence()
                if isinstance(sentence, dict) and \
                        RecognitionResult_is_end(sentence):
                    collected.append(sentence)

            def on_error(self, result):
                errors.append(str(getattr(result, "message", result)))

        def RecognitionResult_is_end(sentence: dict) -> bool:
            return sentence.get("end_time") is not None

        recognition = Recognition(
            model=self.model, callback=_Callback(), format="pcm",
            sample_rate=SAMPLE_RATE)
        recognition.start()
        try:
            with open(pcm_path, "rb") as fh:
                while True:
                    frame = fh.read(FRAME_BYTES)
                    if not frame:
                        break
                    recognition.send_audio_frame(frame)
        finally:
            recognition.stop()
        if errors:
            raise AsrError(f"Bailian ASR error: {errors[0][:300]}")
        return collected

    # -- public API ---------------------------------------------------
    def transcribe(self, audio_path: str) -> list[dict]:
        path = Path(audio_path)
        if not path.exists():
            raise AsrError(f"audio file not found: {path}")
        cache = self._cache_file(path)
        if cache.exists():
            return json.loads(cache.read_text(encoding="utf-8"))
        seconds = self._duration(path)
        cost = estimate_asr_cost_cny(seconds)
        with tempfile.TemporaryDirectory() as tmp:
            pcm = self._decode_pcm(path, Path(tmp)) \
                if self._recognize_fn is None else path
            ticket = self.ledger.reserve(cost, "asr", requires_key=self._recognize_fn is None)
            raw = self._recognize_streaming(pcm)
        self.ledger.record(ticket, "asr", self.model, cost,
                           audio_seconds=round(seconds, 2),
                           audio_sha256=cache.stem[4:20])
        sentences = parse_sentences(raw)
        cache.write_text(json.dumps(sentences, ensure_ascii=False,
                                    indent=2), encoding="utf-8")
        return sentences

    def transcribe_url(self, file_url: str, *, duration_seconds=None) -> list[dict]:
        """paraformer-v2 file transcription; needs a public URL."""
        if type(duration_seconds) not in (int, float) or not 0 < duration_seconds <= 1200:
            raise ValueError("URL 转写需提供已核实的时长，最多 1200 秒")
        cost = estimate_asr_cost_cny(duration_seconds)
        import dashscope
        from dashscope.audio.asr import Transcription
        dashscope.api_key = self._api_key()
        ticket = self.ledger.reserve(cost, "asr_url")
        task = Transcription.async_call(model=FILE_ASR_MODEL,
                                        file_urls=[file_url])
        result = Transcription.wait(task=task)
        if getattr(result, "status_code", None) != 200:
            raise AsrError("URL 转写未确认成功，请核对预留费用")
        self.ledger.record(ticket, "asr_url", FILE_ASR_MODEL, cost, audio_seconds=duration_seconds)
        sentences: list[dict] = []
        output = getattr(result, "output", None) or {}
        for item in output.get("results") or []:
            transcript_url = item.get("transcription_url")
            if not transcript_url:
                continue
            import httpx
            data = httpx.get(transcript_url, timeout=60.0).json()
            for transcript in data.get("transcripts") or []:
                sentences += parse_sentences(transcript.get("sentences")
                                             or [])
        return sentences
