"""FakeTTS: zero-cost narration placeholder.

Implements the TtsProvider shape from docs/model-services-design.md
(synthesize_sentence(text, voice) -> audio path; caller probes duration),
but produces a silent WAV whose length is estimated from the text.
No paid API is called; budget gate stays 0. Swap in the Bailian
CosyVoice provider later without changing callers.

Duration model (documented parameters, roughly 4.5 CJK chars/second):
  CJK char        0.22 s
  latin/digit     0.09 s
  punctuation     0.25 s pause (，。；：、,.!?！？)
  whitespace      0.03 s
  minimum         1.2 s per sentence
"""
from __future__ import annotations

import hashlib
import math
import struct
import wave
from pathlib import Path

from .textnorm import normalize_for_speech

CJK_SECONDS = 0.22
LATIN_SECONDS = 0.09
PUNCT_SECONDS = 0.25
SPACE_SECONDS = 0.03
MIN_SECONDS = 1.2
SAMPLE_RATE = 24000
_PUNCT = set("，。；：、,.!?！？…—")


def estimate_duration(text: str) -> float:
    total = 0.0
    for ch in text:
        if ch.isspace():
            total += SPACE_SECONDS
        elif ch in _PUNCT:
            total += PUNCT_SECONDS
        elif "\u4e00" <= ch <= "\u9fff":
            total += CJK_SECONDS
        else:
            total += LATIN_SECONDS
    return max(MIN_SECONDS, round(total, 3))


def write_silent_wav(path: str | Path, duration: float) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(math.ceil(duration * SAMPLE_RATE))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(struct.pack("<%dh" % frames, *([0] * frames)))
    return path


class FakeTtsProvider:
    """TtsProvider-compatible; voice is accepted and ignored."""

    def __init__(self, cache_dir: str | Path):
        self.cache_dir = Path(cache_dir)

    def synthesize_sentence(self, text: str, voice: str = "fake") -> str:
        text = normalize_for_speech(text)  # same spoken text as real TTS
        key = hashlib.sha256(f"fake|{voice}|{text}".encode("utf-8")).hexdigest()[:16]
        out = self.cache_dir / f"tts_{key}.wav"
        if not out.exists():
            write_silent_wav(out, estimate_duration(text))
        return str(out)
