import json

import pytest

from app.scriptgen import ScriptGenerator, ScriptGenError
from app.tts_bailian import BudgetExceeded

GOOD = {
    "title": "等比数列求和", "width": 1920, "height": 1080, "fps": 30,
    "scenes": [
        {"scene_id": "s01", "route": "html", "template": "title",
         "title": "等比数列求和公式", "kicker": "数学推导",
         "steps": [{"say": "大家好，今天推导等比数列的求和公式。"}]},
        {"scene_id": "s02", "route": "html", "template": "formula_steps",
         "title": "错位相减法",
         "steps": [{"latex": "S_n = a_1 \\frac{1-q^n}{1-q} \\quad (q \\ne 1)",
                    "say": "最后得到求和公式，注意 q 不能等于一。"}]},
    ],
}
BAD_TEMPLATE = json.loads(json.dumps(GOOD))
BAD_TEMPLATE["scenes"][1]["template"] = "bar_chart"  # invented template


def make_gen(tmp_path, replies, budget=1.0):
    calls = []

    gen_calls = []

    def chat(messages):
        calls.append(messages)
        if "审校" in messages[0]["content"]:  # math self-review pass
            return json.dumps({"pass": True, "issues": []}), {
                "prompt_tokens": 1000, "completion_tokens": 100}
        gen_calls.append(messages)
        return replies[min(len(gen_calls) - 1, len(replies) - 1)], {
            "prompt_tokens": 1000, "completion_tokens": 800}

    gen = ScriptGenerator(tmp_path / "cache", budget_cny=budget,
                          ledger_path=tmp_path / "usage.json",
                          chat_fn=chat, latex_validator=lambda xs: None)
    return gen, calls


def test_generate_ok_and_cache_hit(tmp_path):
    gen, calls = make_gen(tmp_path, [json.dumps(GOOD, ensure_ascii=False)])
    raw, info = gen.generate("等比数列求和公式推导", duration_seconds=8)
    assert raw["title"] == "等比数列求和"
    assert info["retries"] == 0 and info["estimated_cny"] > 0
    raw2, info2 = gen.generate("等比数列求和公式推导", duration_seconds=8)
    assert info2["cached"] is True and len(calls) == 2  # generation + review, cache hit adds none


def test_validation_failure_retries_with_error_feedback(tmp_path):
    gen, calls = make_gen(tmp_path, [
        json.dumps(BAD_TEMPLATE, ensure_ascii=False),
        json.dumps(GOOD, ensure_ascii=False)])
    raw, info = gen.generate("等比数列求和公式推导", duration_seconds=8)
    assert info["retries"] == 1
    assert "bar_chart" in calls[1][-1]["content"]  # error fed back


def test_retry_exhaustion_keeps_raw_output(tmp_path):
    gen, calls = make_gen(tmp_path, ["not json at all"])
    with pytest.raises(ScriptGenError):
        gen.generate("等比数列求和公式推导", duration_seconds=8)
    assert len(calls) == 3  # initial + 2 retries, review never reached
    assert list((tmp_path / "cache").glob("*.failed.txt"))


def test_budget_gate_refuses_before_call(tmp_path):
    gen, calls = make_gen(tmp_path, [json.dumps(GOOD)], budget=0.001)
    with pytest.raises(BudgetExceeded):
        gen.generate("等比数列求和公式推导", duration_seconds=8)
    assert calls == []


def test_shared_ledger_counts_existing_tts_entries(tmp_path):
    ledger = tmp_path / "usage.json"
    ledger.write_text(json.dumps({
        "budget_cny": 1.0, "total_estimated_cny": 0.15232,
        "entries": [{"model": "cosyvoice-v3-flash",
                     "estimated_cny": 0.15232}]}), encoding="utf-8")
    gen, calls = make_gen(tmp_path, [json.dumps(GOOD, ensure_ascii=False)])
    gen.ledger_path = ledger
    gen.generate("等比数列求和公式推导", duration_seconds=8)
    assert gen.total_estimated_cny() > 0.15232
    kinds = [e.get("kind") for e in
             json.loads(ledger.read_text(encoding="utf-8"))["entries"]]
    assert "llm_scriptgen" in kinds
