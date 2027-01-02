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

import asyncio
import json
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from .budget import BudgetLedger, billing_scope, billing_summary
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from .presets import PRESETS
from .cache_policy import maintain, configured_quota
from .guard import LocalGuard, audit_logger, redact
from .processes import managed_run, checkpoint, Cancelled
from fastapi.exceptions import RequestValidationError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT / "output"

PAGE = Path(__file__).with_name("workbench.html").read_text(encoding="utf-8")


def _default_runner(job: dict, output_dir: Path, ledger_path=None, stop=None) -> dict:
    """Run the existing CLI pipeline for one job (real generation)."""
    folder = output_dir / "jobs" / job["id"]
    video = "demo-" + job["id"] + ".mp4"
    cmd = [sys.executable, "-X", "utf8", "-m", "app.cli", "--topic=" + job["topic"],
           "--preset", job.get("preset", "classic"),
           "--duration", str(job["duration"]), "--aspect", job["aspect"],
           "--job-dir", str(folder), "--work", str(folder / "work"),
           "--out", str(folder / video)]
    if job.get("parent") or job.get("demo") or job.get("imported"):
        cmd[cmd.index("--topic=" + job["topic"])] = str(folder / "storyboard.json")
        cmd.extend(["--tts", "local" if job.get("demo") or job.get("local") else ("fake" if job["silent"] else "bailian")])
    elif job.get("draft"):
        cmd.append("--generate-only")
    if not job.get("demo") and not job.get("silent") and not job.get("draft"):
        if job.get("vision"):
            cmd.append("--repair-review")
            if job.get("multi_frame"):
                cmd.append("--multi-frame")
        if job.get("semantic"):
            cmd.append("--semantic-images")
    if job.get("no_target"):
        cmd.append("--no-target")
    if job.get("images"):
        cmd.append("--match-images")
    if job.get("subject"):
        cmd += ["--subject=" + job["subject"]]
    if job.get("director"):
        if not job.get("demo") and not (os.getenv("BAILIAN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")):
            raise RuntimeError("在线导演缺少百炼密钥，可选择离线演示")
        cmd = [sys.executable, "-X", "utf8", "-m", "app.director", str(folder.resolve())]
    env=dict(os.environ, EDU_JOB_ID=job["id"],
             EDU_LEDGER_PATH=str(Path(ledger_path or output_dir/"tts-usage.json").resolve()),
             EDU_SCENE_CACHE=str((output_dir/"scene-cache").resolve()))
    env.pop("EDU_ACCESS_TOKEN",None)
    if job.get("demo") or (job.get("parent") and job.get("silent")):
        for secret in ("BAILIAN_API_KEY","DASHSCOPE_API_KEY"):
            env.pop(secret,None)
    with (folder / "run.log").open("wb") as log:
        result = managed_run(cmd, cwd=ROOT, stop=stop, stdout=log, stderr=subprocess.STDOUT,
                                timeout=1800, env=env)
    if result.returncode != 0:
        if job.get("director"):
            raise RuntimeError("导演任务中止，请检查任务目录的 run.log、mcp.log 和 pipeline.log")
        raise RuntimeError("数学审核未通过" if (folder / "rejected.json").exists()
                           else "生成失败，请查看任务目录 run.log")
    if job.get("draft"):
        return {"draft": True}
    report = json.loads((folder / "work" / "report.json").read_text(encoding="utf-8"))
    if stop is None:
        (folder / video).replace(output_dir / video)
    return {"preset":report["preset"],"video": video, "seconds": report["duration_seconds"],
            "reused": len(report["reused_scenes"]), "repairs": len(report["repairs"]),
            "shots":len(report.get("matched_shots",{})),
            "quality": report["quality"], "voice": report["voice"],
            "review_frames":(report.get("review") or {}).get("frames",0),
            "elapsed": report["elapsed_seconds"],
            "unchecked": sum(c["rule"] == "unverified" for c in report["math_checks"])}


def create_app(output_dir: str | Path = DEFAULT_OUTPUT_DIR,
               ledger_path: str | Path | None = None,
               pipeline_runner=None) -> FastAPI:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = Path(ledger_path) if ledger_path else (
        output_dir / "tts-usage.json")
    ledger = BudgetLedger(ledger_path)
    controls = {}
    logger = audit_logger(output_dir)
    jobs: dict[str, dict] = {}
    lock = threading.Lock()
    pool = ThreadPoolExecutor(max_workers=1)
    root = output_dir / "jobs"
    root.mkdir(exist_ok=True)

    def persist(job):
        folder = root / job["id"]
        folder.mkdir(exist_ok=True)
        tmp = folder / "status.tmp"
        tmp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        tmp.replace(folder / "status.json")

    def load_jobs(recover=False):
        jobs.clear()
        for file in root.glob("*/status.json"):
            try:
                old = json.loads(file.read_text(encoding="utf-8"))
                if not isinstance(old, dict) or not all(k in old for k in
                        ("id", "status", "topic", "duration", "aspect", "subject", "created_at")):
                    continue
            except (OSError, ValueError):
                continue
            if file.parent.name != old["id"]:
                continue
            if recover and old["status"] in ("queued", "running", "cancelling"):
                old.update(status="failed", error="服务重启，任务已中断")
                persist(old)
            jobs[old["id"]] = old

    load_jobs()

    @asynccontextmanager
    async def lifespan(application):
        # A dedicated SQLite lock is released by the OS even after abrupt process exit.
        with closing(sqlite3.connect(output_dir/"worker.lock.sqlite3", timeout=0)) as owner:
            try:
                owner.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                raise RuntimeError("无法独占任务目录，请检查是否已有工作台运行") from exc
            load_jobs(recover=True)
            quota = configured_quota()
            if quota is not None:
                logger.info(json.dumps(dict(at=time.time(),cache=maintain(output_dir,quota,True))))
            try:
                yield
            finally:
                from starlette.concurrency import run_in_threadpool
                await run_in_threadpool(pool.shutdown, wait=True)
                for handler in logger.handlers:
                    handler.close()

    def snapshot(job, charges=None):
        item = job.copy()
        if item.get("error"):
            item["error"]=redact(item["error"])
        if charges is not None and job.get("billing_version") == 1:
            item["billing"] = billing_summary(charges, job["id"])
        trace = root / job["id"] / "director.json"
        if trace.exists():
            try:
                item["trace"] = json.loads(trace.read_text(encoding="utf8"))
                for step in item["trace"]["steps"]:
                    if step.get("result", {}).get("preset"):
                        item["preset"] = step["result"]["preset"]
            except (ValueError, OSError):
                pass
        path = root / job["id"] / "stages.json"
        if path.exists():
            try:
                events = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                return item
            item["events"] = events
            if job["status"] == "running" and events:
                item["stage"] = events[-1]["label"]
        return item

    app = FastAPI(title="EduVideo Agent", version="0.2.0", lifespan=lifespan)

    app.add_middleware(LocalGuard, logger=logger, token=os.getenv("EDU_ACCESS_TOKEN",""))

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, exc):
        return JSONResponse({"detail":"请求格式或字段类型错误"},422)

    @app.exception_handler(HTTPException)
    async def expected_error(request, exc):
        return JSONResponse({"detail":redact(exc.detail)},exc.status_code,headers=exc.headers)

    from . import studio
    studio.attach(app, output_dir, ledger_path)

    @app.get("/studio.js")
    def studio_script():
        return FileResponse(ROOT/"app"/"studio.js",media_type="text/javascript")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "eduvideo-agent"}

    @app.get("/studio", response_class=HTMLResponse)
    def index() -> str:
        return PAGE

    @app.get("/", response_class=HTMLResponse)
    @app.get("/demo", response_class=HTMLResponse)
    def demo_home() -> str:
        return Path(__file__).with_name("demo.html").read_text(encoding="utf-8")

    @app.get("/creator.js")
    def creator_script():
        return FileResponse(Path(__file__).with_name("creator.js"), media_type="text/javascript")

    @app.get("/creator.css")
    def creator_styles():
        return FileResponse(Path(__file__).with_name("creator.css"), media_type="text/css")

    def storyboard(job_id):
        with lock:
            if job_id not in jobs or jobs[job_id]["status"] != "done":
                raise HTTPException(404, "任务不存在或尚未完成")
        file = root / job_id / "storyboard.json"
        if not file.is_file():
            raise HTTPException(404, "没有可编辑分镜")
        return json.loads(file.read_text(encoding="utf-8"))

    @app.get("/api/jobs/{job_id}/storyboard")
    def get_storyboard(job_id: str):
        return storyboard(job_id)

    @app.get("/api/jobs/{job_id}/approval")
    def load_approval(job_id: str):
        storyboard(job_id)
        path = root / job_id / "approval.json"
        return json.loads(path.read_text(encoding="utf8")) if path.exists() else None

    @app.post("/api/jobs/{job_id}/approval")
    def save_approval(job_id: str, body: dict):
        board = storyboard(job_id)
        scenes = body.get("scenes")
        log = body.get("log", [])
        if (body.get("step") not in (0, 1, 2, 3) or not isinstance(scenes, list)
                or len(scenes) != len(board["scenes"])
                or not isinstance(log, list)
                or any(not isinstance(e, dict) or not isinstance(e.get("name"), str)
                       or not isinstance(e.get("at"), (int, float)) for e in log)
                or any(not isinstance(s, dict) or not isinstance(s.get("steps"), list)
                       or not isinstance(s.get("title"), str) for s in scenes)
                or len(json.dumps(body)) > 500000):
            raise HTTPException(422, "审批内容无效或过长")
        with lock:
            path = root / job_id / "approval.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf8")
            tmp.replace(path)
        return {"saved": True}

    @app.post("/api/knowledge")
    def lookup(body:dict):
        from .knowledge import retrieve
        try:
            return retrieve(body.get("text"),body.get("query"))
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    from .skills import CATALOG, OPTIONAL, validate_modes

    @app.get("/api/skills")
    def list_skills():
        return {key: dict(meta, optional=key in OPTIONAL) for key, meta in CATALOG.items()}

    @app.post("/api/jobs")
    async def create_job(request: Request):
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise HTTPException(415, "JSON required")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(422, "Invalid JSON")
        if not isinstance(body, dict):
            raise HTTPException(422, "Object required")
        if "director" in body and type(body["director"]) is not bool:
            raise HTTPException(422, "导演模式参数错误")
        audience = body.get("audience", "")
        if not isinstance(audience, str) or len(audience)>80:
            raise HTTPException(422,"受众说明最多 80 字")
        try:
            modes = validate_modes(body.get("skill_modes", {}))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        director = body.get("director",False)
        preferred = body.get("preferred_preset", "") if director else ""
        if not isinstance(preferred,str) or (preferred and preferred not in PRESETS):
            raise HTTPException(422,"未知导演风格偏好")
        preset = body.get("preset", "classic")
        if not isinstance(preset, str) or preset not in PRESETS:
            raise HTTPException(422, "未知视频预设")
        if "manuscript" in body:
            title = body.get("topic")
            aspect = body.get("aspect","16:9")
            if not isinstance(title,str) or not 1<=len(title.strip())<=36 or aspect not in ("16:9","9:16"):
                raise HTTPException(422,"请填写不超过 36 字的标题并选择画幅")
            try:
                raw=studio.manuscript(body["manuscript"],title.strip())
                preparation=[]
                if body.get("asset_id") is not None:
                    studio.shot_path(output_dir/"studio",body["asset_id"])
                    for scene in raw["scenes"]:
                        if scene["template"] == "narrative":
                            scene["shot"] = body["asset_id"]
                            break
                    else:
                        raise ValueError("使用素材需要至少一句普通旁白")
                if body.get("match") is True:
                    from .asset_library import supplement
                    await asyncio.to_thread(supplement,output_dir/"studio",raw,"",
                        lambda name: preparation.append(dict(name=name,at=time.time())))
                if body.get("multimodal") is True:
                    if body.get("confirm") is not True:
                        raise HTTPException(422,"请确认发送至百炼")
            except ValueError as exc:
                raise HTTPException(422,str(exc)) from exc
            job=dict(id=uuid.uuid4().hex[:12], imported=True,no_target=True,topic=title.strip(),aspect=aspect,preparation=preparation,
                     subject=None,preset=preset,status="queued",error=None,draft=True,
                     parent=None,images=False,silent=True,duration=80,multimodal=body.get("multimodal") is True,
                     created_at=time.strftime("%Y-%m-%d %H:%M:%S"))
            if body.get("render") is True and body.get("confirmed") is True:
                job.update(draft=False, silent=body.get("silent") is not False)
            return enqueue(job,raw)
        if "retry" in body:
            key = body["retry"]
            if not isinstance(key, str) or body.get("confirmed") is not True:
                raise HTTPException(422, "请确认重试")
            with lock:
                old = jobs.get(key)
                if not old or old["status"] != "failed":
                    raise HTTPException(409, "仅可重试失败任务")
                job = {k: old[k] for k in ("topic", "duration", "aspect", "subject", "parent",
                       "draft", "silent", "images", "demo", "semantic", "vision", "preset", "director", "skill_modes", "audience", "preferred_preset", "skill_semantic", "multi_frame", "multimodal", "imported", "local", "no_target") if k in old}
            edited = None
            if job.get("parent") or job.get("demo") or job.get("imported"):
                file = root / key / "storyboard.json"
                if not file.is_file():
                    raise HTTPException(409, "缺少原分镜，请重新创建任务")
                edited = json.loads(file.read_text(encoding="utf-8"))
            job.update(id=uuid.uuid4().hex[:12], retry_of=key, status="queued", error=None,
                       created_at=time.strftime("%Y-%m-%d %H:%M:%S"))
            refs=None
            if old.get("revision"):
                refs=json.loads((root/key/"references.json").read_text(encoding="utf8"))
                job["revision"]=old["revision"]
            if old.get("source"):
                refs=json.loads((root/key/"references.json").read_text(encoding="utf8"))
                job.update(source=old["source"],lines=old["lines"])
            return enqueue(job, edited, refs)
        if "demo" in body:
            demos = {"circle": ("auto-circle-equation-v2", "圆的方程"),
                     "physics": ("physics-vt", "速度与时间图像"),
                     "series": ("auto-geometric-series", "等比数列求和")}
            name = body["demo"]
            if not isinstance(name, str) or name not in demos:
                raise HTTPException(422, "未知演示样例")
            slug, title = demos[name]
            aspect = body.get("aspect", "16:9")
            if aspect not in ("16:9", "9:16"):
                raise HTTPException(422, "无效的画幅")
            raw = json.loads((ROOT / "examples" / slug / "storyboard.json").read_text(encoding="utf-8"))
            job = dict(id=uuid.uuid4().hex[:12], demo=name, preferred_preset=preferred, skill_modes=modes, director=director, audience=audience, preset=preset, topic=title, duration=80,
                       subject=None, aspect=aspect, status="queued", error=None, parent=None,
                       draft=False, silent=False, semantic=False, vision=False, images=False,
                       created_at=time.strftime("%Y-%m-%d %H:%M:%S"))
            if body.get("draft") is True:
                job.update(draft=True, director=False, preset=preferred or (
                    "focus" if aspect == "9:16" else "classic" if name == "physics" else "chalk"))
            return enqueue(job, raw)
        parent = body.get("parent")
        edited = None
        if parent is not None:
            if not isinstance(parent, str) or body.get("confirmed") is not True:
                raise HTTPException(422, "请确认审核分镜")
            edited = storyboard(parent)
            fields = body.get("fields")
            if not isinstance(fields, list) or len(fields) != len(edited["scenes"]):
                raise HTTPException(422, "分镜数量不一致")
            order = body.get("order", list(range(len(fields))))
            if (not isinstance(order, list) or any(type(i) is not int for i in order)
                    or sorted(order) != list(range(len(fields)))):
                raise HTTPException(422, "分镜顺序无效")
            edited["scenes"] = [edited["scenes"][i] for i in order]
            for scene, changes in zip(edited["scenes"], fields):
                if not isinstance(changes, dict) or not isinstance(changes.get("steps"), list):
                    raise HTTPException(422, "分镜结构错误")
                title = changes.get("title")
                if not isinstance(title, str) or not 1 <= len(title.strip()) <= 150:
                    raise HTTPException(422, "标题须为 1 至 150 字")
                scene["title"] = title.strip()
                if scene["template"]=="narrative":
                    label=changes.get("kicker",scene.get("kicker"))
                    if label not in (*studio.TAGS,"讲解"):
                        raise HTTPException(422,"无效讲解类型")
                    scene["kicker"]=label
                    shot=changes.get("shot",scene.get("shot"))
                    if shot:
                        try:
                            studio.shot_path(output_dir/"studio",shot)
                        except ValueError as exc:
                            raise HTTPException(422,str(exc)) from exc
                    scene["shot"]=shot or None
                if len(scene["steps"]) != len(changes["steps"]):
                    raise HTTPException(422, "步骤数量不一致")
                for step, patch in zip(scene["steps"], changes["steps"]):
                    if not isinstance(patch, dict):
                        raise HTTPException(422, "步骤格式错误")
                    for key in ("say", "latex", "text"):
                        if key in patch:
                            value = patch[key]
                            if not isinstance(value, str) or len(value) > 1000:
                                raise HTTPException(422, "字段长度超限")
                            step[key] = value.strip()
            from .storyboard import parse_storyboard
            from .math_checks import check_board
            try:
                check_board(parse_storyboard(edited))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            original = jobs[parent]
            if "preset" not in body:
                preset = original.get("preset", "classic")
            body.setdefault("aspect", original["aspect"])
            body.update({k: original[k] for k in ("topic", "subject", "duration", "images")})
        topic, subject = body.get("topic"), body.get("subject")
        if not isinstance(topic, str) or not 1 <= len(topic.strip()) <= 200:
            raise HTTPException(422, "知识点须为 1 至 200 字")
        topic = topic.strip()
        if subject is not None and (not isinstance(subject, str) or len(subject) > 50):
            raise HTTPException(422, "学科须在 50 字内")
        aspect = body.get("aspect", "16:9")
        if aspect not in ("16:9", "9:16"):
            raise HTTPException(422, "Invalid aspect")
        duration = body.get("duration", 80)
        if type(duration) is not int:
            raise HTTPException(422, "Invalid duration")
        if not 30 <= duration <= 300:
            raise HTTPException(422, "duration must be 30-300 seconds")
        job = {"id": uuid.uuid4().hex[:12], "topic": topic,
               "no_target": bool(parent and original.get("no_target")),
               "local": bool(parent and body.get("local") is True),
               "preferred_preset":preferred, "skill_semantic": director and parent is None and body.get("skill_semantic") is True,
               "multi_frame": body.get("vision") is True and body.get("multi_frame") is True,
               "skill_modes": modes, "director": director and parent is None, "audience": audience,
               "preset": preset, "parent": parent, "draft": parent is None and body.get("draft") is True,
               "silent": parent is not None and (body.get("silent") is not False or body.get("local") is True),
               "semantic": body.get("semantic") is True, "vision": body.get("vision") is True,
               "images": body.get("images") is True,
               "subject": body.get("subject"), "duration": duration,
               "aspect": aspect, "status": "queued", "error": None,
               "created_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        refs=None
        if parent:
            approval = load_approval(parent)
            if approval:
                job["approvals"] = approval.get("log", [])[-50:]
        if body.get("revision") and not parent:
            source_id = body["revision"]
            if not isinstance(source_id, str):
                raise HTTPException(422, "无效的版本")
            source_board = storyboard(source_id)
            saved = load_approval(source_id)
            if saved and body.get("use_approval") is True:
                source_board = saved
            job["revision"] = source_id
            try:
                refs = [{"title": s["title"], "script": [p["say"] for p in s["steps"]]}
                        for s in source_board["scenes"]]
            except (KeyError, TypeError):
                raise HTTPException(422, "请检查原稿的分镜与旁白")
            if len(json.dumps(refs, ensure_ascii=False)) > 12000:
                raise HTTPException(422, "原稿过长，请在分镜中直接编辑")
        if body.get("use_notes") is True and not parent:
            from .knowledge import retrieve
            try:
                refs=retrieve(body.get("notes"),topic)
            except ValueError as exc:
                raise HTTPException(422,str(exc)) from exc
            if not refs:
                raise HTTPException(422,"讲义未命中，请调整知识点或关闭讲义选项")
            job["source"]=str(body.get("source") or "本地讲义")[:100]
            job["lines"]=[r["line"] for r in refs]
        return enqueue(job, edited, refs)

    def enqueue(job, edited, refs=None):
        with lock:
            if sum(j["status"] in ("queued", "running", "cancelling") for j in jobs.values()) >= 4:
                raise HTTPException(429, "队列已满，请稍后再试")
            if job.get("retry_of") and any(
                    j.get("retry_of") == job["retry_of"] and j["status"] in ("queued", "running", "cancelling")
                    for j in jobs.values()):
                raise HTTPException(409, "重试任务正在执行")
            job["queued_at"] = time.time()
            job["billing_version"] = 1
            if refs:
                folder=root/job["id"]
                folder.mkdir()
                (folder/"references.json").write_text(json.dumps(refs,ensure_ascii=False),encoding="utf8")
            if edited is not None:
                folder = root / job["id"]
                folder.mkdir()
                (folder / "storyboard.json").write_text(
                    json.dumps(edited, ensure_ascii=False, indent=2), encoding="utf-8")
            persist(job)
            jobs[job["id"]] = job
            stop = controls[job["id"]] = threading.Event()

        def run() -> None:
            with lock:
                if stop.is_set():
                    controls.pop(job["id"],None)
                    return
                job["started_at"] = time.time()
                job["status"] = "running"
                persist(job)
            try:
                with billing_scope(job["id"]):
                    if job.get("skill_semantic") and job.get("director") and not job.get("demo"):
                        job.setdefault("preparation",[]).append(dict(name="技能语义匹配",at=time.time()))
                        from .skills import Skills
                        from .materials import BailianEmbeddingProvider
                        provider = BailianEmbeddingProvider(output_dir/"embedding-cache",ledger_path=ledger_path)
                        scores = Skills(job).semantic_route(job,provider)
                        with lock:
                            job["skill_scores"] = scores
                            job["semantic_skills"] = [k for k,v in scores.items() if v >= .72][:2]
                            persist(job)
                    if job.get("multimodal"):
                        job.setdefault("preparation",[]).append(dict(name="讲稿混合检索",at=time.time()))
                        path = root/job["id"]/"storyboard.json"
                        board = json.loads(path.read_text(encoding="utf8"))
                        app.state.retrieve("match", {"confirm":True}, board, stop=stop)
                        tmp = path.with_suffix(".tmp")
                        tmp.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf8")
                        tmp.replace(path)
                    checkpoint(stop)
                    if job.get("draft") and (job.get("imported") or job.get("demo")):
                        result = {"draft":True}
                    elif pipeline_runner:
                        result = pipeline_runner(dict(job),output_dir)
                    else:
                        result = _default_runner(dict(job), output_dir, ledger_path, stop)

                with lock:
                    checkpoint(stop)
                    if not pipeline_runner and result.get("video"):
                        (root/job["id"]/result["video"]).replace(output_dir/result["video"])
                    job["status"] = "done"
                    job["result"] = result
            except Cancelled:
                with lock:
                    job.update(status="cancelled",error=None)
            except subprocess.TimeoutExpired:
                with lock:
                    job.update(status="failed", error="生成超过 30 分钟，请检查本地资源后重试")
            except Exception as exc:  # surfaced in UI, not swallowed
                with lock:
                    job["status"] = "failed"
                    job["error"] = redact(exc.detail if isinstance(exc, HTTPException) else exc)

            finally:
                with lock:
                    if stop.is_set():
                        job.update(status="cancelled",error=None)
                    controls.pop(job["id"],None)
                    job["finished_at"] = time.time()
                    logger.info(json.dumps(dict(at=time.time(),job=job["id"],status=job["status"])))
                    persist(job)

        pool.submit(run)
        return JSONResponse(job, status_code=202)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(job_id: str, body:dict):
        if body.get("confirm") is not True:
            raise HTTPException(422,"请确认取消任务")
        with lock:
            job=jobs.get(job_id)
            if not job:
                raise HTTPException(404,"任务不存在")
            if job["status"] not in ("queued","running","cancelling") or job_id not in controls:
                raise HTTPException(409,"任务已结束")
            controls[job_id].set()
            if job["status"]=="queued":
                job.update(status="cancelled",finished_at=time.time())
            else:
                job["status"]="cancelling"
            persist(job)
            return {"status":job["status"]}

    @app.get("/api/scene-cache")
    def preview_cache():
        quota = configured_quota()
        return dict(maintain(output_dir, quota or 2048*1024**2), automatic=quota is not None)

    @app.get("/api/jobs")
    def list_jobs() -> list[dict]:
        charges = ledger.snapshot()
        with lock:
            return sorted((snapshot(j, charges) for j in jobs.values()),
                          key=lambda j: j["created_at"], reverse=True)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        with lock:
            job = jobs.get(job_id)
        if not job:
            raise HTTPException(404, "job not found")
        return snapshot(job, ledger.snapshot())

    from . import observability

    @app.get("/api/metrics")
    def metrics():
        with lock:
            records = [dict(j) for j in jobs.values()]
        return observability.aggregate(output_dir, records, ledger.snapshot())

    @app.get("/api/jobs/{job_id}/trace")
    def job_trace(job_id: str):
        with lock:
            if job_id not in jobs:
                raise HTTPException(404, "任务不存在")
            job = dict(jobs[job_id])
        charges = ledger.snapshot()
        result = observability.trace(root/job_id, job, charges)
        previous = []
        seen = {job_id}
        while len(seen) < 30:
            key = job.get("parent") or job.get("revision") or job.get("retry_of")
            if not key or key in seen:
                break
            seen.add(key)
            approvals = job.get("approvals", [])
            with lock:
                if key not in jobs:
                    break
                job = dict(jobs[key])
            prior = observability.trace(root/key, job, charges)
            previous.append(dict(id=key, topic=job["topic"], events=prior["events"] + approvals))
        result["previous"] = previous[::-1]
        return result

    @app.post("/api/videos/favorite")
    def favorite_video(body: dict):
        name, favorite = body.get("name"), body.get("favorite")
        if (not isinstance(name, str) or type(favorite) is not bool
                or Path(name).name != name or not name.endswith(".mp4")
                or not (output_dir / name).is_file()):
            raise HTTPException(422, "请选择有效的本地视频")
        with closing(sqlite3.connect(output_dir / "favorites.sqlite3")) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS favorites (name TEXT PRIMARY KEY)")
            db.execute("INSERT OR IGNORE INTO favorites VALUES (?)" if favorite else
                       "DELETE FROM favorites WHERE name = ?", (name,))
        return {"favorite": favorite}

    @app.get("/api/videos")
    def list_videos() -> list[dict]:
        favorites = set()
        if (output_dir / "favorites.sqlite3").exists():
            with closing(sqlite3.connect(output_dir / "favorites.sqlite3")) as db:
                db.execute("CREATE TABLE IF NOT EXISTS favorites (name TEXT PRIMARY KEY)")
                favorites = {row[0] for row in db.execute("SELECT name FROM favorites")}
        videos = []
        for path in sorted(output_dir.glob("*.mp4"),
                           key=lambda p: p.stat().st_mtime, reverse=True):
            stat = path.stat()
            videos.append({"name": path.name, "size": stat.st_size,
                           "modified": stat.st_mtime, "favorite": path.name in favorites,
                           "url": f"/videos/{quote(path.name)}"})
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
        from .budget import BudgetLedger
        if ledger_path.exists() or Path(str(ledger_path) + ".sqlite3").exists():
            data = BudgetLedger(ledger_path).snapshot()
            return {"budget_cny": data.get("budget_cny", 1.0),
                    "total_estimated_cny":
                        data.get("total_estimated_cny", 0.0),
                    "count": len(data.get("entries", [])),
                    "pending_cny": round(sum(v["amount"] for v in data.get("pending", {}).values()), 6),
                    "entries": data.get("entries", [])[-20:]}
        return {"budget_cny": 1.0, "total_estimated_cny": 0.0,
                "entries": [], "count": 0, "pending_cny": 0}

    return app


app = create_app()
