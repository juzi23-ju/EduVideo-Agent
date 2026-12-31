import pytest

from app.tts_bailian import (BailianTtsProvider, BudgetExceeded,
                             billing_chars, estimate_cost_cny)


def test_billing_chars_cjk_counts_double():
    assert billing_chars("求根公式") == 8
    assert billing_chars("x=3") == 3
    assert estimate_cost_cny("求" * 5000) == pytest.approx(0.8)


def test_budget_gate_refuses_before_call(tmp_path):
    calls = []
    provider = BailianTtsProvider(
        tmp_path / "cache", budget_cny=0.001,
        ledger_path=tmp_path / "usage.json",
        synthesize_fn=lambda t, v: calls.append(t) or b"mp3")
    with pytest.raises(BudgetExceeded):
        provider.synthesize_sentence("同学们好，今天推导求根公式。" * 10,
                                     voice="longxiaoxia_v3")
    assert calls == []  # gate fires before any API call


def test_cache_hit_no_call_no_charge(tmp_path):
    calls = []
    provider = BailianTtsProvider(
        tmp_path / "cache", budget_cny=1.0,
        ledger_path=tmp_path / "usage.json",
        synthesize_fn=lambda t, v: calls.append(t) or b"fake-mp3-bytes")
    first = provider.synthesize_sentence("判别式决定根的个数。",
                                         voice="longxiaoxia_v3")
    total_after_first = provider.total_estimated_cny()
    second = provider.synthesize_sentence("判别式决定根的个数。",
                                          voice="longxiaoxia_v3")
    assert first == second
    assert len(calls) == 1
    assert total_after_first > 0
    assert provider.total_estimated_cny() == total_after_first


def test_cumulative_ledger_enforces_cap(tmp_path):
    provider = BailianTtsProvider(
        tmp_path / "cache", budget_cny=0.01,
        ledger_path=tmp_path / "usage.json",
        synthesize_fn=lambda t, v: b"x")
    provider.synthesize_sentence("第一句讲稿内容在这里。", voice="v1")
    with pytest.raises(BudgetExceeded):
        for i in range(50):
            provider.synthesize_sentence(f"第{i}句不同的讲稿内容继续合成。",
                                         voice="v1")
