"""Batch 1: duration control, speech normalization, math self-review.
All mock-based; no paid API is called."""
import json

import pytest

from app.scriptgen import ScriptGenerator, estimate_storyboard_duration
from app.textnorm import normalize_for_speech
from app.tts_bailian import BailianTtsProvider


# -- 2. speech normalization ------------------------------------------
@pytest.mark.parametrize("raw,expected", [
    ("二分之一就是 1/2", "二分之一就是 二分之一"),
    ("概率是 50%", "概率是 百分之五十"),
    ("圆周率约等于 3.14", "圆周率约等于 三点一四"),
    ("x²=9，所以 x=3 或 x=-3", "x的平方等于九，所以 x等于三 或 x等于负三"),
    ("注意 q≠1", "注意 q不等于一"),
    ("首项 a_1，公比 q", "首项 a一，公比 q"),
    ("根号 √2 是无理数", "根号 根号二 是无理数"),
    ("2×3÷6=1", "二乘以三除以六等于一"),
    ("直角是 90°", "直角是 九十度"),
    ("第3步看判别式 Δ>0", "第三步看判别式 德尔塔大于零"),
    ("sin x 的周期是 2π", "sin x 的周期是 二派"),
    ("x^2+2x+1=0", "x的平方加二x加一等于零"),
])
def test_normalize_math_narration(raw, expected):
    assert normalize_for_speech(raw) == expected


def test_normalize_keeps_latin_variables():
    assert normalize_for_speech("变量 x、q、a 都保持字母") == \
        "变量 x、q、a 都保持字母"


def test_tts_provider_speaks_normalized_text(tmp_path):
    heard = []
    provider = BailianTtsProvider(
        tmp_path / "cache", budget_cny=1.0,
        ledger_path=tmp_path / "usage.json",
        synthesize_fn=lambda t, v: heard.append(t) or b"mp3")
    provider.synthesize_sentence("答案是 1/2，也就是 50%。",
                                 voice="longxiaoxia_v3")
    assert heard == ["答案是 二分之一，也就是 百分之五十。"]


# -- helpers ------------------------------------------------------------
def board_with_say(say: str) -> dict:
    return {
        "title": "测试主题", "width": 1920, "height": 1080, "fps": 30,
        "scenes": [
            {"scene_id": "s01", "route": "html", "template": "title",
             "title": "测试主题", "kicker": "数学推导",
             "steps": [{"say": say}]},
            {"scene_id": "s02", "route": "html", "template": "formula_steps",
             "title": "推导",
             "steps": [{"latex": "x = 1", "say": say}]},
        ],
    }


SHORT = board_with_say("这一句很短。")
LONG_SAY = "这一部分我们仔细看公式的每一步变化，理解它为什么成立。" * 7
LONG = board_with_say(LONG_SAY)  # ~80s by the duration model


def make_gen(tmp_path, gen_replies, review_replies=None, budget=1.0):
    calls = {"gen": [], "review": []}
    review_replies = review_replies or [
        json.dumps({"pass": True, "issues": []})]

    def chat(messages):
        if "审校" in messages[0]["content"]:
            calls["review"].append(messages)
            idx = min(len(calls["review"]) - 1, len(review_replies) - 1)
            return review_replies[idx], {"prompt_tokens": 1000,
                                          "completion_tokens": 100}
        calls["gen"].append(messages)
        idx = min(len(calls["gen"]) - 1, len(gen_replies) - 1)
        return gen_replies[idx], {"prompt_tokens": 1000,
                                   "completion_tokens": 800}

    gen = ScriptGenerator(tmp_path / "cache", budget_cny=budget,
                          ledger_path=tmp_path / "usage.json",
                          chat_fn=chat, latex_validator=lambda xs: None)
    return gen, calls


# -- 1. duration control --------------------------------------------------
def test_duration_estimate_uses_fake_tts_model():
    assert estimate_storyboard_duration(SHORT) < 10
    assert 64 <= estimate_storyboard_duration(LONG) <= 96


def test_short_script_is_expanded_via_feedback(tmp_path):
    gen, calls = make_gen(tmp_path, [
        json.dumps(SHORT, ensure_ascii=False),
        json.dumps(LONG, ensure_ascii=False)])
    raw, info = gen.generate("测试主题", duration_seconds=80)
    assert info["duration_rounds"] == 1
    assert info["duration_within_tolerance"] is True
    assert abs(info["duration_deviation_pct"]) <= 20
    assert "扩写" in calls["gen"][1][-1]["content"]
    assert "偏差" in calls["gen"][1][-1]["content"]


def test_duration_accepted_after_two_rounds(tmp_path):
    gen, calls = make_gen(tmp_path, [json.dumps(SHORT, ensure_ascii=False)])
    raw, info = gen.generate("测试主题", duration_seconds=80)
    assert info["duration_rounds"] == 2
    assert info["duration_within_tolerance"] is False  # accepted, noted
    assert len(calls["gen"]) == 3  # initial + 2 adjustments


# -- 3. math self-review ----------------------------------------------------
def test_review_pass_archives_review_json(tmp_path):
    gen, calls = make_gen(tmp_path, [json.dumps(LONG, ensure_ascii=False)])
    review_path = tmp_path / "examples" / "auto-x" / "review.json"
    raw, info = gen.generate("测试主题", duration_seconds=80,
                             review_path=review_path)
    assert info["review"]["pass"] is True
    assert json.loads(review_path.read_text(encoding="utf-8"))["pass"] is True
    kinds = [e.get("kind") for e in json.loads(
        (tmp_path / "usage.json").read_text(encoding="utf-8"))["entries"]]
    assert "llm_review" in kinds  # review cost in shared ledger


def test_review_issues_trigger_one_correction_round(tmp_path):
    bad_review = json.dumps({"pass": False, "issues": [{
        "scene_id": "s02", "severity": "error",
        "description": "未写明 q 不等于 1 的条件",
        "suggestion": "在公式旁注明 q≠1"}]}, ensure_ascii=False)
    good_review = json.dumps({"pass": True, "issues": []})
    gen, calls = make_gen(
        tmp_path,
        [json.dumps(LONG, ensure_ascii=False),
         json.dumps(LONG, ensure_ascii=False)],  # corrected storyboard
        review_replies=[bad_review, good_review])
    raw, info = gen.generate("测试主题", duration_seconds=80)
    assert info["review"]["pass"] is True
    assert info["review"]["correction_rounds"] == 1
    assert len(calls["review"]) == 2  # initial + re-review
    assert "q 不等于 1" in calls["gen"][1][-1]["content"]


def test_unparseable_review_is_not_pass(tmp_path):
    gen, calls = make_gen(
        tmp_path, [json.dumps(LONG, ensure_ascii=False)] * 2,
        review_replies=["这不是JSON", "还是不是JSON"])
    raw, info = gen.generate("测试主题", duration_seconds=80)
    assert info["review"]["pass"] is False
