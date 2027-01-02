"""Read-only projections for the local dashboard. Do not include prompts or credentials."""
from collections import defaultdict
import json
from statistics import mean

from .evaluation import benchmark


def read(path):
    try:
        data = json.loads(path.read_text(encoding="utf8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def tokens(row):
    usage = row.get("usage") or {}
    incoming = row.get("prompt_tokens")
    if incoming is None:
        incoming = usage.get("prompt_tokens", usage.get("input_tokens"))
    outgoing = row.get("completion_tokens")
    if outgoing is None:
        outgoing = usage.get("completion_tokens", usage.get("output_tokens"))
    if incoming is None and outgoing is None:
        return usage.get("total_tokens")
    return (incoming or 0)+(outgoing or 0)


def trace(folder, job, ledger):
    events = []
    def event(at, name, status="", **detail):
        events.append(dict(at=at,name=name,status=status,**detail))
    for key,label in (("queued_at","提交任务"),("started_at","开始执行"),("finished_at","任务结束")):
        if job.get(key):
            event(job[key],label,job["status"] if key=="finished_at" else "")
    for label in job.get("preparation",[]):
        event(label["at"], label["name"])
    director=read(folder/"director.json")
    steps = director.get("steps", [])
    for index, step in enumerate(steps):
        following = steps[index+1] if index+1 < len(steps) else {}
        recovered = bool(step["status"] == "failed" and step.get("recovery")
                         and following.get("tool") == step["tool"] and following.get("status") == "done")
        event(step.get("at"),step["tool"],step["status"],seconds=step.get("seconds"),
              skills=step.get("skills",[]),recovery=step.get("recovery"),recovered=recovered)
    log=folder/"pipeline-events.jsonl"
    if log.is_file():
        with log.open(encoding="utf8") as f:
            for line in f:
                try:
                    item=json.loads(line)
                    event(item["at"],item["label"],run_id=item["run_id"])
                except (KeyError,TypeError,ValueError):
                    continue
    else:
        try:
            stages=json.loads((folder/"stages.json").read_text(encoding="utf8"))
            for stage in stages:
                event(stage.get("at"),stage["label"])
        except (OSError,KeyError,ValueError,TypeError):
            pass
    for row in ledger.get("entries",[]):
        if row.get("job_id")==job["id"]:
            event(row.get("started_at"),row["kind"],"已结算",model=row.get("model"),
                  cost=row["estimated_cny"],tokens=tokens(row),seconds=row.get("elapsed_seconds"),
                  run_id=row.get("run_id"),request_id=row.get("reservation"))
    for request_id,row in ledger.get("pending",{}).items():
        if row.get("job_id")==job["id"]:
            event(row["time"],row["kind"],"预留待核对",reserved=row["amount"],request_id=request_id)
    ordered=sorted(events,key=lambda e:e["at"] or float("inf"))
    next_stage={}
    for event_row in reversed(ordered):
        if event_row.get("run_id") and "request_id" not in event_row and event_row["at"]:
            run=event_row["run_id"]
            if run in next_stage:
                event_row["seconds"]=round(next_stage[run]-event_row["at"],3)
            next_stage[run]=event_row["at"]
    return dict(id=job["id"],parent=job.get("parent"),retry_of=job.get("retry_of"),
                events=ordered)


def aggregate(output,jobs,ledger):
    services=defaultdict(lambda:dict(count=0,cost=0,tokens=0,reported=0,models=[]))
    for row in ledger.get("entries",[]):
        cell=services[row.get("kind","legacy")]
        if row.get("model") and row["model"] not in cell["models"]:
            cell["models"].append(row["model"])
        cell["count"]+=1
        cell["cost"]=round(cell["cost"]+row["estimated_cny"],6)
        n=tokens(row)
        if n is not None:
            cell["tokens"]+=n
            cell["reported"]+=1
    skills=defaultdict(lambda:dict(selected=0,completed=0,calls=0,failed=0,seconds=0))
    traced=attempts=accepted=recovered=0
    waits=[]
    for job in jobs:
        folder=output/"jobs"/job["id"]
        if job.get("started_at") and job.get("queued_at"):
            waits.append(max(0,job["started_at"]-job["queued_at"]))
        if job.get("director") and job["status"] in ("done","failed"):
            director=read(folder/"director.json")
            if director.get("skills"):
                traced+=1
                for key in director["skills"]:
                    skills[key]["selected"]+=1
                    skills[key]["completed"]+=int(job["status"]=="done")
                for step in director.get("steps",[]):
                    for key in step.get("skills",[]):
                        c=skills[key]
                        c["calls"]+=1
                        c["failed"]+=int(step["status"]=="failed")
                        c["seconds"]=round(c["seconds"]+step.get("seconds",0),3)
                if any(s.get("recovery") for s in director.get("steps",[])) and job["status"]=="done":
                    recovered+=1
        # Director copies the chosen report to work/. Count each original take only once.
        reports=list(folder.glob("take-*/work/report.json")) or [folder/"work/report.json"]
        for path in reports:
            report=read(path)
            targets=set(report.get("repair_targets",[]))
            fixes={r["scene_id"] for r in report.get("repairs",[]) if r.get("action")=="subtitle_safe_area"}
            attempts+=len(targets)
            accepted+=len(targets & fixes)
    experiments=sorted((output/"experiments").glob("*/summary.json"), key=lambda p:p.stat().st_mtime,reverse=True)
    latest=read(experiments[0]) if experiments else None
    return dict(services=services,skills=skills,traced=traced,recovered=recovered,
                queue_seconds=round(mean(waits),3) if waits else None,
                repairs=dict(attempts=attempts,accepted=accepted),
                retrieval=benchmark(),experiment=latest,
                experiment_id=experiments[0].parent.name if experiments else None)
