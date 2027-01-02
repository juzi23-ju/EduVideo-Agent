"""Trusted local instructions. Never execute code from skill files."""
import json
from pathlib import Path
import re
from .knowledge import subject_text

ROOT = Path(__file__).resolve().parents[1] / "skills"
CATALOG = json.loads((ROOT / "catalog.json").read_text(encoding="utf8"))
OPTIONAL = {key for key, meta in CATALOG.items() if meta["pattern"]}


def validate_modes(modes):
    if not isinstance(modes, dict) or any(
        key not in OPTIONAL or value not in ("auto", "on", "off")
        for key, value in modes.items()
    ):
        raise ValueError("技能或模式无效")
    return modes


class Skills:
    def __init__(self, job):
        modes = validate_modes(job.get("skill_modes", {}))
        self.available = {k: v["description"] for k, v in CATALOG.items()
                          if modes.get(k) != "off" and not (job.get("draft") and k == "video-review")}
        self.selected = {}
        self.loaded = {}
        subject = str(job.get("subject") or "")
        topic = subject_text(str(job.get("topic") or ""))
        text = topic + " " + subject
        humanities = re.search("历史|语文|英语|政治|文学|美术|音乐", subject)
        if not subject:
            humanities = re.search("历史|诗词|文学|文物|战争|遗址|文化遗产", topic)
        physics = set()
        self.humanities = bool(humanities and not re.search("数学|物理|几何|代数|函数|坐标系", subject))
        if self.humanities:
            text = ""
        elif re.search("自由落体|匀加速|匀速直线|速度与时间|匀速圆周运动", text):
            text = text.replace("圆周运动", "运动")
            physics = {"formula-animation", "coordinate-plotting"}
        for key in self.available:
            if key not in OPTIONAL:
                self.selected[key] = "必需"
            elif modes.get(key) == "on":
                self.selected[key] = "手动"
            elif key in physics or re.search(CATALOG[key]["pattern"], text):
                self.selected[key] = "规则"

        for key in job.get("semantic_skills", []):
            if key in OPTIONAL and key in self.available and not self.humanities:
                self.selected.setdefault(key, "语义")

    def semantic_route(self, job, provider):
        """Supplement keyword matches with at most two high-confidence candidates."""
        from .materials import cosine
        candidates = sorted(OPTIONAL.intersection(self.available).difference(self.selected))
        if not candidates or self.humanities or job.get("demo"):
            return {}
        query = " ".join(filter(None, (job.get("subject"), job["topic"])))
        texts = [CATALOG[k]["description"] + " " + CATALOG[k]["pattern"].replace("|", " ")
                 for k in candidates]
        q, *vectors = provider.embed_texts([query, *texts])
        scores = {k:round(cosine(q,v),4) for k,v in zip(candidates,vectors)}
        return dict(sorted(scores.items(), key=lambda pair:-pair[1]))

    def add(self, keys):
        if not isinstance(keys, list) or any(not isinstance(k, str) or k not in OPTIONAL
                                            or k not in self.available for k in keys):
            raise ValueError("不能加载未授权技能")
        for key in keys:
            self.selected.setdefault(key, "模型")

    def for_tool(self, tool):
        return [key for key in self.selected if tool in CATALOG[key]["tools"]]

    def context(self, tool=None):
        keys = self.for_tool(tool) if tool else self.selected
        lines = []
        for key in keys:
            if key not in self.loaded:
                raw = (ROOT / key / "SKILL.md").read_text(encoding="utf8")
                body = raw.split("---", 2)[-1].strip()
                if not body or len(body) > 1200:
                    raise ValueError("技能指令为空或过长")
                self.loaded[key] = body
            lines.append(f"[{key}] {self.loaded[key]}")
        return "\n".join(lines)

    def inspect(self, scenes):
        templates = {s.template for s in scenes}
        flags = []
        active = self.for_tool("inspect_storyboard")
        if "coordinate-plotting" in active and not templates.intersection(
                {"parabola", "parabola_sweep", "function_graph", "geometry_circle", "geometry_ellipse", "vt_graph"}):
            flags.append("未使用坐标模板，请确认是否需要图示")
        if "formula-animation" in active and not any(
                s.template == "formula_steps" and len(s.steps) > 1 for s in scenes):
            flags.append("未发现多步公式推导")
        if "math-teaching" in active and "conclusion" not in templates:
            flags.append("未发现独立总结幕，请核对结论")
        return flags
