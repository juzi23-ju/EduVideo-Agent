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
