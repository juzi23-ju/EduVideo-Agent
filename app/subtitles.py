"""SRT generation from narration sentences + cumulative durations.

Per model-services-design: self-produced narration does not need ASR;
the subtitle timeline is sentences aligned to measured/estimated durations.
"""
from __future__ import annotations


def _ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(entries: list[tuple[str, float]]) -> str:
    """entries: [(text, duration_seconds), ...] in playback order."""
    lines: list[str] = []
    cursor = 0.0
    for i, (text, duration) in enumerate(entries, start=1):
        if duration <= 0:
            raise ValueError(f"subtitle entry {i} duration must be positive")
        lines += [str(i), f"{_ts(cursor)} --> {_ts(cursor + duration)}", text, ""]
        cursor += duration
    return "\n".join(lines)


def split_captions(entries, limit=32):
    """Keep measured sentence boundaries. Interpolate only within long sentences."""
    from .textnorm import normalize_for_speech
    from .tts_fake import estimate_duration
    out = []
    for text, duration in entries:
        rest = text.strip()
        chunks = []
        while len(rest) > limit:
            cuts = [i+1 for i, c in enumerate(rest[:limit]) if c in "，。；！？、：,;!? "]
            cut = cuts[-1] if cuts and cuts[-1] >= limit//2 else limit
            if len(rest) - cut < 5:
                cut = len(rest)//2
            chunks.append(rest[:cut])
            rest = rest[cut:]
        chunks.append(rest)
        if len(chunks) == 1 or duration < len(chunks)*0.85:
            out.append((text, duration))
            continue
        weights = [estimate_duration(normalize_for_speech(c)) for c in chunks]
        spare = duration - 0.85*len(chunks)
        times = [0.85 + spare*w/sum(weights) for w in weights]
        times[-1] = duration - sum(times[:-1])
        out.extend(zip(chunks, times))
    return out
