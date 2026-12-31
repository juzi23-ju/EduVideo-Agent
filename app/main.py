"""EduVideo Agent web UI (batch4).

Single-page UI (no frontend build): submit a topic, watch job status,
play finished videos, see the shared budget ledger. Binds 127.0.0.1
by default via the documented uvicorn command:

  .venv\\Scripts\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765

Jobs run the existing CLI pipeline in a background thread. Tests
inject a fake pipeline_runner; no paid API is called by importing or
by the test suite.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "output"

PAGE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>EduVideo Agent</title>
<style>
body{font-family:"Microsoft YaHei",sans-serif;background:#0f1b2d;color:#e8eef6;
margin:0;padding:24px}h1{font-size:22px}label{display:block;margin:10px 0 4px}
input,select{width:100%;max-width:520px;padding:8px;border-radius:6px;
border:1px solid #35506e;background:#16283f;color:#e8eef6}
button{margin-top:14px;padding:9px 22px;border:0;border-radius:6px;
background:#2e86ab;color:#fff;cursor:pointer}
.card{background:#16283f;border:1px solid #24405e;border-radius:10px;
padding:16px;margin:16px 0;max-width:760px}
video{width:100%;max-width:720px;border-radius:8px;background:#000}
small{color:#8fa6bf}.err{color:#ff9c9c}
</style></head><body>
<h1>EduVideo Agent · 知识点出片</h1>
<div class="card">
<label>知识点</label><input id="topic" placeholder="如：勾股定理的证明">
<label>学科（可选）</label><input id="subject" placeholder="如：数学">
<label>目标时长（秒）</label><input id="duration" type="number" value="80" min="30" max="300">
<label>画幅</label><select id="aspect"><option>16:9</option><option>9:16</option></select>
<br><button onclick="submitJob()">生成视频</button>
<div id="msg"></div>
</div>
<div class="card"><h3>任务</h3><div id="jobs">加载中…</div></div>
<div class="card"><h3>成片</h3><div id="videos">加载中…</div></div>
<div class="card"><h3>费用账本</h3><div id="usage">加载中…</div></div>
<script>
async function submitJob(){
  const body={topic:document.getElementById('topic').value,
    subject:document.getElementById('subject').value||null,
    duration:parseInt(document.getElementById('duration').value||'80'),
    aspect:document.getElementById('aspect').value};
  const r=await fetch('/api/jobs',{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const d=await r.json();
  document.getElementById('msg').innerHTML=r.ok?
    '已提交，任务 '+d.id:'<span class="err">'+(d.detail||'提交失败')+'</span>';
  refresh();
}
async function refresh(){
  const jobs=await (await fetch('/api/jobs')).json();
  document.getElementById('jobs').innerHTML=jobs.length?jobs.map(j=>
    '<div>'+j.topic+' · '+j.status+(j.error?' <span class="err">'+j.error+'</span>':'')
    +' <small>'+j.created_at+'</small></div>').join(''):'暂无任务';
  const vids=await (await fetch('/api/videos')).json();
  document.getElementById('videos').innerHTML=vids.length?vids.map(v=>
    '<div><div>'+v.name+' <small>'+(v.size/1048576).toFixed(2)+' MB</small></div>'
    +'<video controls src="'+v.url+'"></video></div>').join(''):'暂无成片';
  const u=await (await fetch('/api/usage')).json();
  document.getElementById('usage').innerHTML=
    '累计估算 '+u.total_estimated_cny+' 元 / 上限 '+u.budget_cny+' 元，共 '
    +u.entries.length+' 条记录';
}
refresh(); setInterval(refresh,3000);
</script></body></html>"""


def _default_runner(job: dict, output_dir: Path) -> dict:
    """Run the existing CLI pipeline for one job (real generation)."""
    cmd = [sys.executable, "-m", "app.cli", "--topic", job["topic"],
           "--duration", str(job["duration"]),
           "--aspect", job["aspect"]]
    if job.get("subject"):
        cmd += ["--subject", job["subject"]]
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    tail = (result.stdout + result.stderr).strip().splitlines()[-5:]
    if result.returncode != 0:
        raise RuntimeError("; ".join(tail) or "pipeline failed")
    return {"log_tail": tail}


def create_app(output_dir: str | Path = DEFAULT_OUTPUT_DIR,
               ledger_path: str | Path | None = None,
               pipeline_runner=None) -> FastAPI:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(ledger_path) if ledger_path else (
        output_dir / "tts-usage.json")
    runner = pipeline_runner or _default_runner
    jobs: dict[str, dict] = {}
    lock = threading.Lock()

    app = FastAPI(title="EduVideo Agent", version="0.2.0")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "eduvideo-agent"}

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return PAGE

    @app.post("/api/jobs")
    async def create_job(request: Request):
        body = await request.json()
        topic = str(body.get("topic") or "").strip()
        if not topic:
            raise HTTPException(422, "topic required")
        aspect = body.get("aspect") or "16:9"
        if aspect not in ("16:9", "9:16"):
            raise HTTPException(422, "aspect must be 16:9 or 9:16")
        try:
            duration = int(body.get("duration") or 80)
        except (TypeError, ValueError):
            raise HTTPException(422, "duration must be an integer")
        if not 30 <= duration <= 300:
            raise HTTPException(422, "duration must be 30-300 seconds")
        job = {"id": uuid.uuid4().hex[:12], "topic": topic,
               "subject": body.get("subject"), "duration": duration,
               "aspect": aspect, "status": "queued", "error": None,
               "created_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        with lock:
            jobs[job["id"]] = job

        def run() -> None:
            with lock:
                job["status"] = "running"
            try:
                result = runner(dict(job), output_dir)
                with lock:
                    job["status"] = "done"
                    job["result"] = result
            except Exception as exc:  # surfaced in UI, not swallowed
                with lock:
                    job["status"] = "failed"
                    job["error"] = str(exc)[:500]

        threading.Thread(target=run, daemon=True).start()
        return JSONResponse(job, status_code=202)

    @app.get("/api/jobs")
    def list_jobs() -> list[dict]:
        with lock:
            return sorted(jobs.values(),
                          key=lambda j: j["created_at"], reverse=True)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        with lock:
            job = jobs.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        return job

    @app.get("/api/videos")
    def list_videos() -> list[dict]:
        videos = []
        for path in sorted(output_dir.glob("*.mp4"),
                           key=lambda p: p.stat().st_mtime, reverse=True):
            videos.append({"name": path.name, "size": path.stat().st_size,
                           "url": f"/videos/{path.name}"})
        return videos

    @app.get("/videos/{name}")
    def serve_video(name: str):
        # Path traversal guard: only plain filenames inside output_dir.
        if Path(name).name != name or not name.endswith(".mp4"):
            raise HTTPException(404, "video not found")
        path = (output_dir / name).resolve()
        if path.parent != output_dir.resolve() or not path.is_file():
            raise HTTPException(404, "video not found")
        return FileResponse(path, media_type="video/mp4")

    @app.get("/api/usage")
    def usage() -> dict:
        if ledger_path.exists():
            data = json.loads(ledger_path.read_text(encoding="utf-8"))
            return {"budget_cny": data.get("budget_cny", 1.0),
                    "total_estimated_cny":
                        data.get("total_estimated_cny", 0.0),
                    "entries": data.get("entries", [])[-20:]}
        return {"budget_cny": 1.0, "total_estimated_cny": 0.0,
                "entries": []}

    return app


app = create_app()
