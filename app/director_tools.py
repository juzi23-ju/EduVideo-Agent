"""Job-scoped MCP server. Only the host supplies paths and billing permissions."""
import json
from pathlib import Path
import subprocess
import sys
from typing import Annotated, Literal
from pydantic import Field

from mcp.server.fastmcp import FastMCP
from .skills import Skills
from .math_checks import check_board
from .presets import PRESETS
from .scriptgen import estimate_storyboard_duration
from .storyboard import parse_storyboard

ROOT = Path(__file__).resolve().parents[1]


def server(folder: Path):
    job = json.loads((folder / "status.json").read_text(encoding="utf8"))
    skills = Skills(job)
    offline = bool(job.get("demo"))
    mcp = FastMCP("EduVideo", log_level="WARNING")
    board = folder / "storyboard.json"
    state = dict(plan=None, attempts=0, renders=0, ready=offline, checked=False,
                 evaluated=False, finished=False, candidates=[])
    # All render and generation commands have fixed entry points and task-scoped outputs.
    def run(args):
        with (folder / "pipeline.log").open("ab") as log:
            result = subprocess.run([sys.executable, "-u", "-X", "utf8", "-m", "app.cli", *args],
                                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=750)
        if result.returncode:
            raise ValueError("流水线失败，请查看 pipeline.log，数学审核未通过时不能出片")

    def require(condition, message):
        if not condition or state["finished"]:
            raise ValueError(message)

    @mcp.tool()
    def plan_lesson(preset: Literal["classic","paper","chalk","focus"],
                    objective: Annotated[str, Field(min_length=1, max_length=160, pattern=r"\S")],
                    extra_skills: list[str] | None = None,
                    outline: Annotated[list[Annotated[str, Field(min_length=1, max_length=40, pattern=r"\S")]],
                                       Field(min_length=2, max_length=5)] | None = None) -> dict:
        """确定教学目标与风格，用 outline 给出 2 至 5 个依次推进的教学环节，每项最多 40 字。只允许在首次出片前或评估后调整一次。"""
        require(0 < len(objective.strip()) <= 160 and state["renders"] < 2
                and (not state["renders"] or state["evaluated"]), "目标无效或已达重做上限")
        require(not offline or not extra_skills, "离线仅使用本地路由")
        if outline is not None:
            require(2 <= len(outline) <= 5 and all(0 < len(t.strip()) <= 40 for t in outline), "教学环节无效")
        skills.add(extra_skills or [])
        state["plan"] = dict(preset=preset, objective=objective, outline=outline or [])
        state["checked"] = False
        return {"outline":state["plan"]["outline"], "skills":skills.selected, "preset":preset, "style":PRESETS[preset][0], "objective":objective}

    @mcp.tool()
    def write_storyboard(adjustment: str = "") -> dict:
        """在线生成并数学审核分镜。时长偏差或质检失败后可携带调整要求重新生成一次。"""
        require(not offline and state["plan"] and state["attempts"] < 2 and
                len(adjustment) <= 180 and state["renders"] < 2 and
                (not state["renders"] or state["evaluated"]), "禁止生成或超过重试限制")
        state["attempts"] += 1
        state.update(ready=False, checked=False)
        subject = "，".join(filter(None,[job.get("subject"),job.get("audience"),
                            state["plan"]["objective"], " → ".join(state["plan"]["outline"]), adjustment, skills.context("write_storyboard")]))
        run(["--topic="+job["topic"], "--duration", str(job["duration"]),
             "--subject="+subject, "--generate-only", "--job-dir",str(folder)])
        state["ready"] = True
        return {"approved":True, "version":state["attempts"]}

    @mcp.tool()
    def inspect_storyboard() -> dict:
        """检查分镜、估算配音时长，返回模板和待核对公式数量。"""
        require(state["ready"] and state["plan"], "需要先规划且有已审核分镜")
        raw = json.loads(board.read_text(encoding="utf8"))
        parsed = parse_storyboard(raw)
        results = check_board(parsed)
        state["checked"] = True
        return {"skill_notes":skills.inspect(parsed.scenes), "seconds":estimate_storyboard_duration(raw),
                "templates":[s.template for s in parsed.scenes],
                "unchecked":sum(c["rule"]=="unverified" for c in results)}

    @mcp.tool()
    def render_video() -> dict:
        """渲染当前已检查分镜，使用用户指定的配音和审核权限，最多两次。"""
        require(not job.get("draft") and state["ready"] and state["checked"]
                and state["renders"] < 2 and (not state["renders"] or state["evaluated"]),
                "需要通过分镜检查，草稿不可出片，最多渲染两次")
        state["renders"] += 1
        state["evaluated"] = False
        state["checked"] = False
        version = folder / f"take-{state['renders']}"
        version.mkdir()
        script = version / "storyboard.json"
        script.write_bytes(board.read_bytes())
        if (folder/"review.json").is_file():
            (version/"review.json").write_bytes((folder/"review.json").read_bytes())
        args = [str(script), "--tts", "local" if offline else "bailian",
                "--aspect",job["aspect"], "--preset",state["plan"]["preset"],
                "--duration",str(job["duration"]), "--job-dir",str(folder),
                "--out",str(version/"video.mp4"), "--work",str(version/"work")]
        if not offline:
            for key, flag in (("images","--match-images"),("semantic","--semantic-images"),
                              ("vision","--repair-review")):
                if job.get(key):
                    args.append(flag)
        if not offline and job.get("vision") and job.get("multi_frame"):
            args.append("--multi-frame")
        run(args)
        state["last"] = state["renders"]
        return {"take":state["renders"], "preset":state["plan"]["preset"]}

    @mcp.tool()
    def evaluate_video() -> dict:
        """读取本轮成片的时长偏差、规则覆盖和审图结果。未开启的检查返回空值。"""
        take = state["renders"]
        require(take and state.get("last")==take and not state["evaluated"], "请先完成新渲染")
        report = json.loads((folder / f"take-{take}/work/report.json").read_text(encoding="utf8"))
        quality = report["quality"]
        state["evaluated"] = True
        state["candidates"].append(take)
        return {"take":take,"seconds":report["duration_seconds"],
                "deviation_pct":report["actual_deviation_pct"],"metrics":quality["parts"],
                "visual_failures":quality["visual_failures"],"reused":len(report["reused_scenes"])}

    @mcp.tool()
    def finish(take: int) -> dict:
        """交付已评估版本 1 或 2。若只生成草稿，检查分镜后传 0。"""
        if job.get("draft"):
            require(take==0 and state["ready"] and state["checked"], "请先检查草稿")
        else:
            require(take in state["candidates"], "不能交付未评估成片")
        state["finished"] = True
        return {"selected":take,"preset":state["plan"]["preset"] if not take else
                json.loads((folder/f"take-{take}/work/report.json").read_text(encoding="utf8"))["preset"]}

    return mcp


if __name__ == "__main__":
    server(Path(sys.argv[1]).resolve()).run(transport="stdio")
