"""Offline report audit by default. --online evaluates both prompts using the shared budget."""
import argparse
import json
from pathlib import Path
import time
import os
import uuid

from app.scriptgen import ScriptGenerator
from app.budget import BudgetLedger, BudgetExceeded, billing_scope, billing_summary, ledger_file
from app.evaluation import benchmark, paired

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/"output"


def audit(output):
    reports=[]
    paths=[*output.glob("work/*/report.json"),*output.glob("jobs/*/work/report.json")]
    for path in paths:
        try:
            data=json.loads(path.read_text(encoding="utf8"))
            reports.append(dict(name=path.parent.parent.name if path.parent.name=="work" else path.parent.name,
                duration=data["duration_seconds"],elapsed=data.get("elapsed_seconds"),
                deviation=data.get("actual_deviation_pct"),quality=data.get("quality"),
                reused=len(data.get("reused_scenes",[]))))
        except (ValueError,KeyError,OSError):
            continue
    return reports


def compare(topics,folder):
    ledger=ledger_file(OUTPUT/"tts-usage.json")
    rows=[]
    for i,(subject,topic) in enumerate(topics):
        variants=("baseline","fewshot")
        for variant in (variants if i%2==0 else reversed(variants)):
            gen=ScriptGenerator(folder/variant,budget_cny=1,ledger_path=ledger)
            started=time.monotonic()
            job_id=f"ab-{folder.name}-{i}-{variant}"
            stop=False
            record=dict(subject=subject,topic=topic,variant=variant)
            try:
                with billing_scope(job_id):
                    raw,info=gen.generate(topic,subject=subject,variant=variant)
                record.update(valid=True,review=info["review"]["pass"],
                    predicted_deviation=info["duration_deviation_pct"],retries=info["retries"],
                    templates=[sc["template"] for sc in raw["scenes"]])
            except BudgetExceeded:
                record.update(valid=False,error="budget",blocked=True)
                stop=True
            except Exception as exc:
                record.update(valid=False,error=type(exc).__name__)
                stop=any(code in str(exc) for code in ("HTTP 401","HTTP 403","HTTP 429","未配置模型密钥"))
            if stop:
                record["blocked"]=True
            usage=billing_summary(BudgetLedger(ledger).snapshot(),job_id)
            record.update(seconds=round(time.monotonic()-started,2),
                          cost_delta=usage["estimated_cny"],pending_cny=usage["pending_cny"],job_id=job_id)
            rows.append(record)
            with (folder/"results.jsonl").open("a",encoding="utf8") as f:
                f.write(json.dumps(record,ensure_ascii=False)+"\n")
            if stop:
                return rows
    return rows


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--online",action="store_true",help="paid model calls, baseline vs fewshot")
    parser.add_argument("--limit",type=int,default=1)
    args=parser.parse_args()
    groups=json.loads((ROOT/"eval/topics.json").read_text(encoding="utf8"))
    topics=[(k,values[i]) for i in range(max(map(len,groups.values())))
            for k,values in groups.items() if i<len(values)]
    if not 1<=args.limit<=len(topics):
        parser.error("invalid limit")
    summary=dict(topics=len(topics),reports=audit(OUTPUT),retrieval=benchmark())
    OUTPUT.mkdir(exist_ok=True)
    tmp=OUTPUT/(uuid.uuid4().hex+".tmp")
    tmp.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")
    tmp.replace(OUTPUT/"evaluation.json")
    print("Topics:",len(topics),"Local reports:",len(summary["reports"]))
    if args.online:
        if not (os.getenv("BAILIAN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")):
            parser.error("missing model credentials")
        folder=OUTPUT/"experiments"/uuid.uuid4().hex
        folder.mkdir(parents=True)
        print(folder)
        rows=compare(topics[:args.limit],folder)
        report=paired(rows,args.limit)
        (folder/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        print(json.dumps(report,ensure_ascii=False))


if __name__=="__main__":
    main()
