"""Fit the default voice scale from local measured subtitle endpoints."""
import json
import statistics
from pathlib import Path

from app.textnorm import normalize_for_speech
from app.tts_fake import estimate_duration


def samples(root):
    seen = set()
    for path in sorted(root.glob("*/report.json")):
        report = json.loads(path.read_text(encoding="utf8"))
        if report.get("voice") != "longxiaoxia_v3":
            continue
        srt = path.with_name("subtitles.srt")
        if not srt.is_file():
            continue
        blocks = srt.read_text(encoding="utf-8-sig").strip().split("\n\n")
        lines = tuple("".join(b.splitlines()[2:]) for b in blocks)
        if not lines or lines in seen:
            continue
        seen.add(lines)
        baseline = sum(estimate_duration(normalize_for_speech(t)) for t in lines)
        yield path.parent.name, baseline, report["planned_seconds"]


if __name__ == "__main__":
    rows = list(samples(Path("output/work")))
    if len(rows) < 3:
        raise SystemExit("Need at least three unique recordings")
    for name, baseline, measured in rows:
        print(name, round(baseline, 2), measured)
    print("Median scale", round(statistics.median(m/b for _, b, m in rows), 4))
