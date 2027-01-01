"""Bounded visual remediation and explicit, reproducible quality metrics."""
from pathlib import Path
import json
import shutil

from .presets import palette
from . import compose
from .vision_review import review_video


def repair_targets(review):
    targets, blocked = set(), set()
    for frame in review["frames"]:
        issues = frame.get("issues")
        if (frame.get("pass") is False and issues and
                all(isinstance(i, dict) and i.get("type") == "subtitle_occlusion"
                    for i in issues)):
            targets.add(frame["scene_id"])
        elif frame.get("pass") is not True:
            blocked.add(frame["scene_id"])
    return targets - blocked


def protect_subtitles(segments, groups, targets, folder, width, height, log, preset="classic"):
    """Move visual content above the subtitles without changing narration."""
    updated = list(segments)
    for sid in targets:
        for index in groups[sid]:
            result = folder / f"safe-{index}.mp4"
            w, h = int(width*.8)//2*2, int(height*.8)//2*2
            color = palette(preset)["bg"][1:]
            vf = f"scale={w}:{h},pad={width}:{height}:(ow-iw)/2:0:color=0x{color}"
            compose.run([compose._ffmpeg(), "-y", "-i", str(segments[index]),
                         "-vf", vf, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                         str(result)], log)
            updated[index] = result
    return updated


def repair_once(review, timings, provider, work, out, segments, groups, audio,
                srt, width, height, log, preset="classic"):
    targets = repair_targets(review)
    if not targets:
        return review, []
    folder = work / "candidate"
    folder.mkdir(exist_ok=True)
    candidate = folder / "candidate.mp4"
    fixed = protect_subtitles(segments, groups, targets, folder, width, height, log, preset)
    shutil.copyfile(srt, folder / srt.name)
    compose.compose(fixed, audio, folder / srt.name, candidate, folder, log, width, height, preset)
    checked = review_video(candidate, [t for t in timings if t["scene_id"] in targets],
                           provider, folder)
    if not checked["pass"] or abs(compose.probe_duration(candidate) - compose.probe_duration(out)) > .1:
        return review, []
    def key(frame):
        return frame["scene_id"], frame.get("frame_at")
    expected = {key(f) for f in review["frames"] if f["scene_id"] in targets}
    replacement = {key(f): f for f in checked["frames"]}
    if replacement.keys() != expected or not all(f.get("pass") is True for f in replacement.values()):
        return review, []
    frames = [replacement.get(key(f), f) for f in review["frames"]]
    final = dict(review, frames=frames, **{"pass": all(f["pass"] for f in frames)})
    # Preserve the first review even after accepting the repaired video.
    shutil.copyfile(work / "review-frames.json", work / "initial-review.json")
    temp = Path(out).with_suffix(".repair.tmp")
    shutil.copyfile(candidate, temp)
    temp.replace(out)
    (work / "review-frames.json").write_text(json.dumps(final, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    return final, [{"scene_id": sid, "action": "subtitle_safe_area"} for sid in sorted(targets)]


def metrics(report, review=None):
    checks = report["math_checks"]
    verified = sum(c["rule"] != "unverified" for c in checks)
    drift = abs(report["duration_seconds"] - report["planned_seconds"])
    deviation = report["actual_deviation_pct"]
    parts = {
        "timeline": int(drift <= 0.15) * 100,
        "duration": None if deviation is None else int(abs(deviation) <= 10) * 100,
        "formula_coverage": round(100*verified/len(checks)) if checks else None,
        "visual": None,
    }
    if review and review["frames"]:
        parts["visual"] = round(100*sum(f["pass"] is True for f in review["frames"])
                                / len(review["frames"]))
    return {"parts": parts, "drift_seconds": round(drift, 3),
            "needs_review": [c for c in checks if c["rule"] == "unverified"],
            "visual_failures": sorted({f["scene_id"] for f in (review or {}).get("frames", [])
                                if f["pass"] is not True})}
