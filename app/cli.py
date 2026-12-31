"""One-command pipeline: storyboard JSON -> demo mp4.

Usage (after . scripts/env.ps1):
  .venv\\Scripts\\python.exe -m app.cli examples/quadratic/storyboard.json
  .venv\\Scripts\\python.exe -m app.cli --topic "等比数列求和公式推导" --slug auto-geometric-series
Default zero cost: FakeTTS silent narration. --tts bailian uses real
CosyVoice voice under a hard cumulative budget cap (default 1 CNY).
--topic generates the storyboard with a Bailian LLM (scriptgen, same
shared budget ledger) and defaults to real-voice TTS; --generate-only
stops after writing the storyboard JSON.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from . import compose as compose_mod
from .render_html import HtmlRenderer
from .render_manim import render_manim_scene
from .storyboard import ASPECTS, aspect_dimensions, load_storyboard
from .subtitles import build_srt
from .tts_bailian import DEFAULT_VOICE, BailianTtsProvider
from .tts_fake import FakeTtsProvider, estimate_duration

ROOT = Path(__file__).resolve().parents[1]


def run_image_gen(args) -> int:
    """--image-gen: ComfyUI txt2img -> output/materials/ + register."""
    from .comfyui_client import (DEFAULT_BASE_URL, DEFAULT_NEGATIVE,
                                 ComfyClient, ComfyError)
    from .materials import (BailianEmbeddingProvider,
                            FakeEmbeddingProvider, MaterialLibrary)
    try:
        width_s, height_s = args.image_size.lower().split("x", 1)
        width, height = int(width_s), int(height_s)
    except ValueError:
        raise SystemExit("--image-size must look like 1024x576")
    client = ComfyClient(base_url=args.comfyui_url or DEFAULT_BASE_URL)
    try:
        client.ensure_running(start=args.comfyui_start)
        result = client.generate(
            args.image_gen, ROOT / "output" / "materials",
            negative=args.image_negative or DEFAULT_NEGATIVE,
            width=width, height=height, steps=args.image_steps,
            seed=args.image_seed,
            lock_path=ROOT / "output" / ".gpu.lock")
    except ComfyError as exc:
        print(f"image-gen failed: {exc}", file=sys.stderr)
        return 1
    if args.embedding == "fake":
        provider = FakeEmbeddingProvider()
    else:
        provider = BailianEmbeddingProvider(
            ROOT / "output" / "embedding-cache",
            budget_cny=args.budget,
            ledger_path=ROOT / "output" / "tts-usage.json")
    library = MaterialLibrary(
        args.materials_db or ROOT / "data" / "materials.db", provider)
    try:
        item = library.add(result["path"], result["prompt"],
                           tags=["comfyui", "generated"], kind="image")
    finally:
        library.close()
    print(json.dumps({"image": result, "material": item},
                     ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EduVideo storyboard -> mp4")
    parser.add_argument("storyboard", nargs="?", default=None)
    parser.add_argument("--topic", default=None,
                        help="knowledge topic: LLM-generate storyboard, then render")
    parser.add_argument("--subject", default=None)
    parser.add_argument("--duration", type=int, default=80,
                        help="target seconds for generated storyboard")
    parser.add_argument("--slug", default=None,
                        help="generated storyboard dir name under examples/")
    parser.add_argument("--generate-only", action="store_true",
                        help="with --topic: only write storyboard JSON")
    parser.add_argument("--llm-model", default=None)
    parser.add_argument("--out", default=None,
                        help="default: output/demo-<storyboard dir>.mp4")
    parser.add_argument("--work", default=None)
    parser.add_argument("--tts", choices=["fake", "bailian"], default=None)
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--aspect", choices=sorted(ASPECTS), default=None,
                        help="canvas aspect 16:9 (1920x1080) or 9:16 "
                             "(1080x1920 portrait); default: storyboard size")
    parser.add_argument("--budget", type=float, default=1.0,
                        help="cumulative budget cap in CNY (shared ledger)")
    parser.add_argument("--review", action="store_true",
                        help="after composing, VLM-review one frame per "
                             "scene (qwen3-vl-flash, paid, default off)")
    parser.add_argument("--asr", default=None, metavar="AUDIO",
                        help="transcribe an audio file (real narration / "
                             "existing material) and exit; not for "
                             "self-produced TTS subtitles")
    parser.add_argument("--asr-out", default=None,
                        help="ASR output path (.srt or .json); "
                             "default: print JSON")
    parser.add_argument("--material-add", default=None, metavar="PATH",
                        help="register a material file and exit")
    parser.add_argument("--desc", default=None,
                        help="material description (with --material-add)")
    parser.add_argument("--tags", default=None,
                        help="comma-separated material tags")
    parser.add_argument("--kind", default=None,
                        choices=["image", "video", "audio", "doc", "other"],
                        help="material kind (default: infer from suffix)")
    parser.add_argument("--material-search", default=None, metavar="QUERY",
                        help="semantic material search and exit")
    parser.add_argument("--material-list", action="store_true",
                        help="list registered materials and exit")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--embedding", choices=["bailian", "fake"],
                        default="bailian",
                        help="embedding provider for material commands")
    parser.add_argument("--materials-db", default=None,
                        help="default: data/materials.db")
    parser.add_argument("--image-gen", default=None, metavar="PROMPT",
                        help="generate one image via local ComfyUI "
                             "(SDXL Turbo) into output/materials/ and "
                             "register it in the material library, "
                             "then exit; needs ComfyUI running and "
                             "tony's go-ahead for real generation")
    parser.add_argument("--image-negative", default=None)
    parser.add_argument("--image-size", default="1024x576",
                        help="WIDTHxHEIGHT, multiples of 8")
    parser.add_argument("--image-steps", type=int, default=4)
    parser.add_argument("--image-seed", type=int, default=None)
    parser.add_argument("--comfyui-url", default=None,
                        help="default: COMFYUI_BASE_URL or "
                             "http://127.0.0.1:8188")
    parser.add_argument("--comfyui-start", action="store_true",
                        help="explicitly launch ComfyUI hidden on "
                             "127.0.0.1 if not running (default off)")
    args = parser.parse_args(argv)
    started = time.time()
    if args.image_gen:
        return run_image_gen(args)
    if args.material_add or args.material_search or args.material_list:
        from .materials import (BailianEmbeddingProvider,
                                FakeEmbeddingProvider, MaterialLibrary)
        if args.embedding == "fake":
            provider = FakeEmbeddingProvider()
        else:
            provider = BailianEmbeddingProvider(
                ROOT / "output" / "embedding-cache",
                budget_cny=args.budget,
                ledger_path=ROOT / "output" / "tts-usage.json")
        library = MaterialLibrary(
            args.materials_db or ROOT / "data" / "materials.db", provider)
        try:
            if args.material_add:
                if not args.desc:
                    parser.error("--material-add requires --desc")
                tags = ([t.strip() for t in args.tags.split(",")
                         if t.strip()] if args.tags else [])
                item = library.add(args.material_add, args.desc,
                                   tags=tags, kind=args.kind)
                print(json.dumps(item, ensure_ascii=False, indent=2))
            elif args.material_search:
                results = library.search(args.material_search,
                                         top_k=args.top_k, kind=args.kind)
                print(json.dumps(results, ensure_ascii=False, indent=2))
            else:
                print(json.dumps(library.list(kind=args.kind),
                                 ensure_ascii=False, indent=2))
        finally:
            library.close()
        return 0
    if args.asr:
        from .asr_bailian import BailianAsrProvider, sentences_to_srt
        provider = BailianAsrProvider(
            ROOT / "output" / "asr-cache", budget_cny=args.budget,
            ledger_path=ROOT / "output" / "tts-usage.json")
        sentences = provider.transcribe(args.asr)
        if args.asr_out and args.asr_out.endswith(".srt"):
            Path(args.asr_out).write_text(sentences_to_srt(sentences),
                                          encoding="utf-8")
            print(f"asr ok: {len(sentences)} sentences -> {args.asr_out}")
        elif args.asr_out:
            Path(args.asr_out).write_text(
                json.dumps(sentences, ensure_ascii=False, indent=2),
                encoding="utf-8")
            print(f"asr ok: {len(sentences)} sentences -> {args.asr_out}")
        else:
            print(json.dumps(sentences, ensure_ascii=False, indent=2))
        return 0
    if bool(args.storyboard) == bool(args.topic):
        parser.error("give exactly one of storyboard path or --topic")
    if args.tts is None:
        args.tts = "bailian" if args.topic else "fake"

    scriptgen_info = None
    if args.topic:
        import hashlib as _hl
        from .scriptgen import DEFAULT_LLM_MODEL, ScriptGenerator
        slug = args.slug or ("auto-" + _hl.sha256(
            args.topic.encode("utf-8")).hexdigest()[:8])
        gen = ScriptGenerator(
            ROOT / "output" / "generated" / "cache",
            budget_cny=args.budget,
            model=args.llm_model or DEFAULT_LLM_MODEL,
            ledger_path=ROOT / "output" / "tts-usage.json")
        sb_dir = ROOT / "examples" / slug
        sb_dir.mkdir(parents=True, exist_ok=True)
        raw, scriptgen_info = gen.generate(
            args.topic, subject=args.subject,
            duration_seconds=args.duration,
            review_path=sb_dir / "review.json")
        sb_path = sb_dir / "storyboard.json"
        sb_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2),
                           encoding="utf-8")
        print(f"scriptgen ok: topic={args.topic!r} model={scriptgen_info['model']} "
              f"cached={scriptgen_info['cached']} retries={scriptgen_info['retries']} "
              f"estimated_cny={scriptgen_info['estimated_cny']} -> {sb_path}")
        print(f"duration: estimated {scriptgen_info['estimated_duration_seconds']}s "
              f"target {scriptgen_info['target_duration_seconds']}s "
              f"deviation {scriptgen_info['duration_deviation_pct']:+.1f}% "
              f"within_tolerance={scriptgen_info['duration_within_tolerance']} "
              f"adjust_rounds={scriptgen_info['duration_rounds']}")
        review = scriptgen_info.get("review") or {}
        print(f"math review: pass={review.get('pass')} "
              f"issues={len(review.get('issues') or [])} "
              f"-> {sb_dir / 'review.json'}")
        args.storyboard = str(sb_path)
        if args.generate_only:
            return 0

    board = load_storyboard(args.storyboard)
    if args.aspect:
        board.width, board.height = aspect_dimensions(args.aspect)
    out = Path(args.out) if args.out else (
        ROOT / "output" / f"demo-{Path(args.storyboard).parent.name}.mp4")
    work = Path(args.work) if args.work else ROOT / "output" / "work" / out.stem
    work.mkdir(parents=True, exist_ok=True)
    log = work / "pipeline.log"
    log.write_text("", encoding="utf-8")

    # Narration plan: per-sentence TTS audio + ffprobe-measured durations.
    if args.tts == "bailian":
        tts = BailianTtsProvider(
            ROOT / "output" / "tts-cache", budget_cny=args.budget,
            ledger_path=ROOT / "output" / "tts-usage.json")
        voice = args.voice
    else:
        tts = FakeTtsProvider(work / "tts-cache")
        voice = "fake"
    plan = []  # (scene, [(step, duration, audio_path)])
    subtitle_entries: list[tuple[str, float]] = []
    for scene in board.scenes:
        rows = []
        for step in scene.steps:
            audio = Path(tts.synthesize_sentence(step.say, voice=voice))
            duration = compose_mod.probe_duration(audio)
            rows.append((step, duration, audio))
            subtitle_entries.append((step.say, duration))
        plan.append((scene, rows))
    total = sum(d for _, rows in plan for _, d, _ in rows)
    print(f"storyboard ok: {len(board.scenes)} scenes, planned duration {total:.1f}s")

    # Validate all LaTeX before rendering anything.
    all_latex = [s.latex for scene in board.scenes for s in scene.steps if s.latex]
    segments: list[Path] = []
    seg_dir = work / "segments"
    seg_dir.mkdir(exist_ok=True)
    frame_hashes: dict[str, str] = {}
    with HtmlRenderer(board.width, board.height) as renderer:
        renderer.validate(all_latex)
        print(f"KaTeX validation ok: {len(all_latex)} formulas")
        for scene, rows in plan:
            scene_duration = sum(d for _, d, _ in rows)
            if scene.route == "html":
                frames = renderer.render_scene_frames(scene, work / "frames" / scene.scene_id)
                for frame in frames:
                    frame_hashes[frame.name + "@" + scene.scene_id] = hashlib.sha256(
                        frame.read_bytes()).hexdigest()
                if scene.template == "title":
                    segments.append(compose_mod.image_segment(
                        frames[0], scene_duration,
                        seg_dir / f"{scene.scene_id}.mp4", board.fps, log,
                        board.width, board.height))
                else:
                    for i, ((step, duration, _), frame) in enumerate(zip(rows, frames)):
                        segments.append(compose_mod.image_segment(
                            frame, duration,
                            seg_dir / f"{scene.scene_id}_{i:02d}.mp4", board.fps, log,
                            board.width, board.height))
            else:
                video = render_manim_scene(scene, scene_duration, work / "manim",
                                           board.width, board.height, board.fps)
                segments.append(compose_mod.video_segment(
                    video, scene_duration, seg_dir / f"{scene.scene_id}.mp4",
                    board.width, board.height, board.fps, log))
            print(f"scene {scene.scene_id} ({scene.route}/{scene.template}) "
                  f"{scene_duration:.1f}s rendered")

    srt = work / "subtitles.srt"
    srt.write_text(build_srt(subtitle_entries), encoding="utf-8")
    audio_files = [audio for _, rows in plan for _, _, audio in rows]
    compose_mod.compose(segments, audio_files, srt, out, work, log,
                        board.width, board.height)
    duration = compose_mod.probe_duration(out)
    report = {"output": str(out), "tts": args.tts, "voice": voice,
              "width": board.width, "height": board.height,
              "tts_estimated_cny": (round(tts.total_estimated_cny(), 4)
                                    if args.tts == "bailian" else 0),
              "duration_seconds": round(duration, 2),
              "planned_seconds": round(total, 2), "scenes": len(board.scenes),
              "scriptgen": scriptgen_info,
              "frame_hashes": frame_hashes, "elapsed_seconds": round(time.time() - started, 1)}
    if args.review:
        from .vision_review import BailianVisionProvider, review_video
        timings, cursor = [], 0.0
        for scene, rows in plan:
            scene_duration = sum(d for _, d, _ in rows)
            timings.append({"scene_id": scene.scene_id,
                            "title": scene.title, "start": cursor,
                            "duration": scene_duration,
                            "say": " ".join(step.say for step, _, _ in rows)})
            cursor += scene_duration
        provider = BailianVisionProvider(
            ROOT / "output" / "vision-cache", budget_cny=args.budget,
            ledger_path=ROOT / "output" / "tts-usage.json")
        review = review_video(out, timings, provider, work)
        report["review"] = {"pass": review["pass"],
                            "frames": len(review["frames"]),
                            "path": str(work / "review-frames.json")}
        print(f"review: pass={review['pass']} "
              f"frames={len(review['frames'])} -> {work / 'review-frames.json'}")
    (work / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(f"done: {out} duration={duration:.2f}s elapsed={report['elapsed_seconds']}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
