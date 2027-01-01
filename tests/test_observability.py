import json
import time
from fastapi.testclient import TestClient
from app.main import create_app
from app.budget import BudgetLedger, BudgetExceeded
from app.evaluation import paired, retrieval_metrics, benchmark
from app.observability import aggregate, tokens
from scripts import evaluate_studio as evaluation


def test_recall_gold_denominator_and_negative():
    r=retrieval_metrics([(["a","b"],["x","b","b"]), (["z"],["z"]),([],["x"]),([],[])])
    assert r["recall1"]==.5 and r["recall3"]==.75 and r["mrr3"]==.75
    assert r["rejection"]==.5 and r["negative"]==2
    assert retrieval_metrics([])["recall3"] is None
    assert benchmark()["assets"]["positive"]==12


def test_pair_and_failure_isolation(tmp_path,monkeypatch):
    class Generator:
        def __init__(self,*a,ledger_path,**kw):
            self.ledger=BudgetLedger(ledger_path)
        def generate(self,topic,subject,variant):
            if topic=="a" and variant=="baseline":
                raise ValueError("bad")
            if topic=="c" and variant=="fewshot":
                raise BudgetExceeded()
            self.ledger.record(self.ledger.reserve(.01,"llm"),"llm","mock",.01)
            return {"scenes":[]},{"review":{"pass":True},"duration_deviation_pct":-3,"retries":0}
    monkeypatch.setattr(evaluation,"ScriptGenerator",Generator)
    monkeypatch.setenv("EDU_LEDGER_PATH",str(tmp_path/"ledger.json"))
    rows=evaluation.compare([("math",s) for s in "abcd"],tmp_path)
    result=paired(rows,4)
    assert len(rows)==6
    assert result["pairs"]==2 and result["incomplete"]==2
    assert result["baseline"]["pass_rate"]==.5
    assert result["fewshot"]["abs_deviation"]==3
    assert rows[1]["cost_delta"]==.01 and rows[0]["cost_delta"]==0
    assert result["errors"]=={"ValueError":1,"budget":1}


def test_token_missing_is_unknown():
    assert tokens({}) is None
    assert tokens(dict(prompt_tokens=8,completion_tokens=2))==10
    assert tokens(dict(usage=dict(total_tokens=22)))==22


def test_metrics_and_history(tmp_path):
    def runner(job,output):
        folder=output/"jobs"/job["id"]
        trace=dict(skills={"video-review":"必需"},steps=[dict(tool="evaluate_video",status="done",
            skills=["video-review"],seconds=1,at=time.time(),recovery="recover")])
        (folder/"director.json").write_text(json.dumps(trace))
        for name in ["take-1/work","work"]:
            path=folder/name
            path.mkdir(parents=True)
            (path/"report.json").write_text(json.dumps(dict(repair_targets=["a","b"],
                repairs=[dict(scene_id="a",action="subtitle_safe_area")])))
        (folder/"pipeline-events.jsonl").write_text('{"label":"render","run_id":"run","at":1}\n{')
        ledger=BudgetLedger(output/"tts-usage.json")
        ledger.record(ledger.reserve(.01,"director"),"director","mock",.01,prompt_tokens=20,completion_tokens=4)
        return {"draft":True}
    with TestClient(create_app(tmp_path,pipeline_runner=runner)) as c:
        assert c.get("/api/jobs/no/trace").status_code==404
        jid=c.post("/api/jobs",json=dict(topic="t",director=True)).json()["id"]
        for _ in range(100):
            if c.get("/api/jobs/"+jid).json()["status"]=="done":
                break
            time.sleep(.02)
        trace=c.get(f"/api/jobs/{jid}/trace").json()["events"]
        assert any(e["name"]=="render" for e in trace)
        assert any(e.get("tokens")==24 for e in trace)
        assert trace[-1]["name"]=="任务结束"
        m=c.get("/api/metrics").json()
        assert m["skills"]["video-review"]["completed"]==1
        assert m["services"]["director"]["tokens"]==24
        assert m["repairs"]==dict(attempts=2,accepted=1)
        assert m["recovered"]==1 and m["experiment"] is None
