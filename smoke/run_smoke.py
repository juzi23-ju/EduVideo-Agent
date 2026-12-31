"""P0 smoke tests for EduVideo Agent. Run with the core .venv python.

Writes smoke/smoke_results.json and smoke/smoke_report.md.
Exit code 0 only if every required check passes.
"""
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("EDUVIDEO_ROOT", r"D:\Projects\EduVideoAgent"))
SMOKE = ROOT / "smoke"
FFMPEG = os.environ.get("FFMPEG_PATH", str(ROOT / ".tools" / "ffmpeg" / "bin" / "ffmpeg.exe"))
FFPROBE = os.environ.get("FFPROBE_PATH", str(ROOT / ".tools" / "ffmpeg" / "bin" / "ffprobe.exe"))
MANIM_PY = os.environ.get("MANIM_PYTHON", str(ROOT / ".venv-manim" / "Scripts" / "python.exe"))

results = []
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def record(name, ok, detail=""):
    results.append({"name": name, "ok": bool(ok), "detail": str(detail)[:2000]})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}"[:500], flush=True)


def run(cmd, timeout=300, env=None):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=env, cwd=str(ROOT))
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def probe(path):
    rc, out = run([FFPROBE, "-v", "error", "-show_streams", "-show_format",
                   "-of", "json", str(path)], timeout=60)
    if rc != 0:
        return None, out
    return json.loads(out), out


def main():
    SMOKE.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".tools" / "playwright-browsers"))
    env["PATH"] = str(Path(FFMPEG).parent) + os.pathsep + env.get("PATH", "")

    # 1. Core imports + SQLite FTS5
    try:
        import fastapi, uvicorn, pydantic, httpx, dotenv, numpy, PIL, pytest, ruff, psutil, playwright  # noqa: F401
        record("core_imports", True, f"python={sys.version.split()[0]} exe={sys.executable}")
    except Exception as e:
        record("core_imports", False, repr(e))
    try:
        db = SMOKE / "smoke.db"
        if db.exists():
            db.unlink()
        con = sqlite3.connect(db)
        con.execute("PRAGMA foreign_keys=ON")
        fk = con.execute("PRAGMA foreign_keys").fetchone()[0]
        con.execute("CREATE VIRTUAL TABLE docs USING fts5(title, body)")
        con.execute("INSERT INTO docs VALUES ('教育视频', 'agent workflow')")
        hit = con.execute("SELECT title FROM docs WHERE docs MATCH 'agent'").fetchone()
        con.close()
        record("sqlite_fts5_foreign_keys", fk == 1 and hit is not None, f"foreign_keys={fk} hit={hit}")
    except Exception as e:
        record("sqlite_fts5_foreign_keys", False, repr(e))

    # 2. FastAPI /health over real HTTP
    proc = None
    try:
        import httpx
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app",
             "--host", "127.0.0.1", "--port", "8765"],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", env=env)
        ok, detail = False, ""
        for _ in range(50):
            time.sleep(0.2)
            try:
                r = httpx.get("http://127.0.0.1:8765/health", timeout=2)
                detail = f"HTTP {r.status_code} {r.text[:200]}"
                ok = r.status_code == 200 and r.json().get("status") == "ok"
                break
            except Exception as e:
                detail = repr(e)
        record("fastapi_health", ok, detail)
    except Exception as e:
        record("fastapi_health", False, repr(e))
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()

    # 3. FFmpeg test clip + ffprobe
    ff_out = SMOKE / "ffmpeg_test.mp4"
    rc, out = run([FFMPEG, "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25",
                   "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "2",
                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(ff_out)],
                  timeout=120, env=env)
    info, _ = probe(ff_out) if ff_out.exists() else (None, "")
    streams = [s.get("codec_name") for s in (info or {}).get("streams", [])]
    record("ffmpeg_libx264_aac", rc == 0 and "h264" in streams and "aac" in streams,
           f"rc={rc} streams={streams} size={ff_out.stat().st_size if ff_out.exists() else 0}")

    # 4. Manim low-quality render (Text only, no MathTex/LaTeX)
    rc, out = run([MANIM_PY, "-m", "manim", "render", "-ql", "--format=mp4",
                   "--media_dir", str(SMOKE / "manim-media"),
                   str(SMOKE / "manim_scene.py"), "EduVideoSmoke"],
                  timeout=600, env=env)
    manim_mp4s = sorted((SMOKE / "manim-media").rglob("EduVideoSmoke.mp4"),
                        key=lambda p: p.stat().st_mtime, reverse=True)
    manim_out = manim_mp4s[0] if manim_mp4s else None
    if manim_out:
        import shutil
        shutil.copyfile(manim_out, SMOKE / "manim_test.mp4")
        manim_out = SMOKE / "manim_test.mp4"
    info, _ = probe(manim_out) if manim_out and manim_out.exists() else (None, "")
    dur = float((info or {}).get("format", {}).get("duration", 0) or 0)
    record("manim_render_chinese_text", rc == 0 and dur > 1.0,
           f"rc={rc} duration={dur:.2f}s file={manim_out} tail={out[-400:]}")

    # 5. Playwright Chromium screenshot of local HTML
    shot = SMOKE / "html_test.png"
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.goto((SMOKE / "html_test.html").as_uri())
            page.wait_for_timeout(300)
            page.screenshot(path=str(shot))
            browser.close()
        from PIL import Image
        with Image.open(shot) as im:
            record("playwright_chromium_screenshot", im.size == (1280, 720),
                   f"size={im.size} bytes={shot.stat().st_size}")
    except Exception as e:
        record("playwright_chromium_screenshot", False, repr(e))

    # 6. Combine Manim clip + HTML frame clip with FFmpeg
    combined = SMOKE / "combined.mp4"
    if manim_out and shot.exists():
        fc = ("[0:v]scale=640:360:force_original_aspect_ratio=decrease,"
              "pad=640:360:(ow-iw)/2:(oh-ih)/2,fps=25,format=yuv420p[v0];"
              "[1:v]scale=640:360,fps=25,format=yuv420p[v1];"
              "[v0][2:a][v1][3:a]concat=n=2:v=1:a=1[v][a]")
        minfo, _ = probe(manim_out)
        mdur = float((minfo or {}).get("format", {}).get("duration", 2.5) or 2.5)
        rc, out = run([FFMPEG, "-y", "-i", str(manim_out),
                       "-loop", "1", "-t", "2", "-i", str(shot),
                       "-f", "lavfi", "-t", f"{mdur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
                       "-f", "lavfi", "-t", "2", "-i", "anullsrc=r=48000:cl=stereo",
                       "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
                       "-c:v", "libx264", "-c:a", "aac", str(combined)],
                      timeout=180, env=env)
        info, _ = probe(combined) if combined.exists() else (None, "")
        dur = float((info or {}).get("format", {}).get("duration", 0) or 0)
        streams = [s.get("codec_name") for s in (info or {}).get("streams", [])]
        record("ffmpeg_combine_manim_html", rc == 0 and dur > 3.0 and "h264" in streams,
               f"rc={rc} duration={dur:.2f}s streams={streams} tail={out[-300:]}")
    else:
        record("ffmpeg_combine_manim_html", False, "manim or screenshot output missing")

    passed = sum(1 for r in results if r["ok"])
    summary = {"passed": passed, "total": len(results), "results": results,
               "mathtex": "not_installed_no_latex", "comfyui_generation": "not_run"}
    (SMOKE / "smoke_results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# EduVideo Agent P0 Smoke Report", "",
             f"Passed: {passed}/{len(results)}", ""]
    for r in results:
        lines.append(f"- [{'x' if r['ok'] else ' '}] {r['name']}: {r['detail']}")
    lines += ["", "- MathTex/LaTeX: not installed (by design, P0 uses Text only)",
              "- ComfyUI generation: not run in this smoke script"]
    (SMOKE / "smoke_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"SMOKE {passed}/{len(results)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
