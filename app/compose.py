"""FFmpeg composition: uniform segments -> concat -> audio + burned subtitles."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ffmpeg() -> str:
    return os.environ.get("FFMPEG_PATH") or str(ROOT / ".tools" / "ffmpeg" / "bin" / "ffmpeg.exe")


def _ffprobe() -> str:
    return os.environ.get("FFPROBE_PATH") or str(ROOT / ".tools" / "ffmpeg" / "bin" / "ffprobe.exe")


def run(cmd: list[str], log: Path) -> None:
    with open(log, "a", encoding="utf-8") as f:
        f.write("$ " + " ".join(cmd) + "\n")
        result = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}), see {log}: {cmd[0]}")


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        [_ffprobe(), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True, timeout=30)
    return float(out.stdout.strip())


def subtitle_style(width: int, height: int) -> str:
    """libass force_style; portrait gets smaller type, side margins for
    wrapping, and a deeper bottom margin above the safe area."""
    if height > width:  # 9:16 portrait
        return ("FontName=Microsoft YaHei,FontSize=11,PrimaryColour=&HFFFFFF,"
                "OutlineColour=&H80000000,BorderStyle=1,Outline=2,Shadow=0,"
                "MarginV=64,MarginL=36,MarginR=36")
    return ("FontName=Microsoft YaHei,FontSize=15,PrimaryColour=&HFFFFFF,"
            "OutlineColour=&H80000000,BorderStyle=1,Outline=2,Shadow=0,MarginV=34")


def image_segment(image: Path, duration: float, out: Path, fps: int, log: Path,
                  width: int = 1920, height: int = 1080) -> Path:
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p")
    run([_ffmpeg(), "-y", "-loop", "1", "-framerate", str(fps), "-i", str(image),
         "-t", f"{duration:.3f}", "-vf", vf, "-r", str(fps), "-c:v", "libx264",
         "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", str(out)], log)
    return out


def video_segment(video: Path, duration: float, out: Path,
                  width: int, height: int, fps: int, log: Path) -> Path:
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p")
    run([_ffmpeg(), "-y", "-i", str(video), "-t", f"{duration:.3f}", "-vf", vf,
         "-r", str(fps), "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-an", str(out)], log)
    return out


def _concat_list(paths: list[Path], list_file: Path) -> Path:
    list_file.write_text(
        "".join(f"file '{p.resolve().as_posix()}'\n" for p in paths), encoding="utf-8")
    return list_file


def compose(segments: list[Path], audio_files: list[Path], srt: Path,
            out: Path, work_dir: Path, log: Path,
            width: int = 1920, height: int = 1080, preset="classic") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    video_list = _concat_list(segments, work_dir / "segments.txt")
    silent_video = work_dir / "video_only.mp4"
    run([_ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(video_list),
         "-c", "copy", str(silent_video)], log)
    audio_list = _concat_list(audio_files, work_dir / "audio.txt")
    narration = work_dir / "narration.wav"
    run([_ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(audio_list),
         "-c:a", "pcm_s16le", str(narration)], log)
    # subtitles filter: run with cwd=work_dir and a relative srt name to
    # avoid Windows drive-letter escaping problems in the filter graph.
    style = subtitle_style(width, height)
    if preset == "paper":
        style = style.replace("&HFFFFFF", "&H462E17").replace("&H80000000", "&HEEF7FA")
    elif preset == "chalk":
        style = style.replace("&HFFFFFF", "&HD6F7FF")
    elif preset == "focus":
        style = style.replace("&H80000000", "&H321618")
    cmd = [_ffmpeg(), "-y", "-i", str(silent_video.resolve()), "-i", str(narration.resolve()),
           "-vf", f"subtitles={srt.name}:force_style='{style}'",
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-shortest", str(out.resolve())]
    with open(log, "a", encoding="utf-8") as f:
        f.write("$ " + " ".join(cmd) + "\n")
        result = subprocess.run(cmd, cwd=work_dir, stdout=f, stderr=subprocess.STDOUT, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"final compose failed, see {log}")
    return out


def clip_segment(image, clip, duration, out, fps, log, width, height):
    """Letterbox a silent looping insert in the reserved part of a narration card."""
    portrait = height > width
    w=int(width*(.88 if portrait else .47))//2*2
    h=w*9//16//2*2
    x=(width-w)//2 if portrait else width-w-int(width*.045)
    y=int(height*.048) if portrait else int(height*.42)-h//2
    graph=(f"[1:v]scale={w}:{h},setsar=1[clip];"
           f"[0:v][clip]overlay={x}:{y},fps={fps},format=yuv420p[v]")
    run([_ffmpeg(),"-y","-loop","1","-framerate",str(fps),"-i",str(image),
         *(["-loop","1"] if str(clip).endswith(".jpg") else ["-stream_loop","-1"]),"-i",str(clip),"-filter_complex",graph,"-map","[v]",
         "-t",f"{duration:.3f}","-an","-c:v","libx264","-crf","18",str(out)],log)
    return out
