"""Batch3: VLM frame review + ASR provider (mock only, zero paid calls)."""
import json

import pytest
from PIL import Image

from app.asr_bailian import (BailianAsrProvider, estimate_asr_cost_cny,
                             parse_sentences, sentences_to_srt)
from app.budget import BudgetExceeded
from app.vision_review import (BailianVisionProvider, FakeVisionProvider,
                               estimate_review_cost_cny, extract_frames,
                               parse_verdict, review_video, scene_frame_plan)

TIMINGS = [
    {"scene_id": "s1", "title": "标题", "start": 0.0, "duration": 4.0,
     "say": "第一句"},
    {"scene_id": "s2", "title": "推导", "start": 4.0, "duration": 10.0,
     "say": "第二句"},
]


def _png(path):
    Image.new("RGB", (320, 180), (20, 30, 60)).save(path)
    return path


# -- frame plan / extraction -------------------------------------------

def test_scene_frame_plan_final_step():
    plan = scene_frame_plan(TIMINGS)
    assert [p["frame_at"] for p in plan] == [3.85, 13.85]


def test_extract_frames_commands(tmp_path):
    cmds = []
    frames = extract_frames(tmp_path / "v.mp4", scene_frame_plan(TIMINGS),
                            tmp_path / "frames", ffmpeg="ffmpeg",
                            runner=cmds.append)
    assert [f.name for f in frames] == ["s1.jpg", "s2.jpg"]
    assert cmds[0][:4] == ["ffmpeg", "-y", "-ss", "3.850"]
    assert cmds[1][3] == "13.850"


# -- verdict parsing ----------------------------------------------------

def test_parse_verdict_ok_and_fenced():
    v = parse_verdict('{"pass": true, "issues": [], "summary": "好"}')
    assert v["pass"] is True
    v = parse_verdict('```json\n{"pass": false, "issues": '
                      '[{"type": "overflow", "detail": "公式溢出"}],'
                      ' "summary": "溢出"}\n```')
    assert v["pass"] is False and v["issues"][0]["type"] == "overflow"


def test_parse_verdict_garbage_is_not_pass():
    assert parse_verdict("看不懂")["pass"] is False
    # pass=true but issues present still fails
    assert parse_verdict(
        '{"pass": true, "issues": [{"type": "other", "detail": "x"}]}'
    )["pass"] is False


# -- vision provider: budget, cache, ledger -----------------------------

def _vision(tmp_path, chat_fn, budget=1.0):
    return BailianVisionProvider(tmp_path / "vcache", budget_cny=budget,
                                 ledger_path=tmp_path / "usage.json",
                                 chat_fn=chat_fn)


def test_vision_judge_records_ledger_and_caches(tmp_path):
    calls = []

    def chat(messages):
        calls.append(messages)
        return ('{"pass": true, "issues": [], "summary": "ok"}',
                {"prompt_tokens": 1000, "completion_tokens": 50})

    provider = _vision(tmp_path, chat)
    img = _png(tmp_path / "f.png")
    assert provider.judge_image(str(img), "prompt", {})["pass"] is True
    assert provider.judge_image(str(img), "prompt", {})["pass"] is True
    assert len(calls) == 1  # second hit cache, no second charge
    ledger = json.loads((tmp_path / "usage.json").read_text("utf-8"))
    assert ledger["entries"][0]["kind"] == "vlm_review"
    assert ledger["total_estimated_cny"] > 0


def test_vision_budget_reject_no_call(tmp_path):
    calls = []
    provider = _vision(tmp_path, lambda m: calls.append(m), budget=0.0)
    with pytest.raises(BudgetExceeded):
        provider.judge_image(str(_png(tmp_path / "f.png")), "p", {})
    assert calls == []
    assert estimate_review_cost_cny() > 0


def test_review_video_fake_provider(tmp_path):
    def runner(cmd):
        _png(cmd[-1].replace(".jpg", ".png"))
        Image.new("RGB", (320, 180)).save(cmd[-1])

    report = review_video(tmp_path / "v.mp4", TIMINGS, FakeVisionProvider(),
                          tmp_path / "work", ffmpeg="ffmpeg", runner=runner)
    assert report["pass"] is True
    assert [f["scene_id"] for f in report["frames"]] == ["s1", "s2"]
    saved = json.loads((tmp_path / "work" / "review-frames.json")
                       .read_text("utf-8"))
    assert saved["pass"] is True


# -- ASR parsing / SRT ---------------------------------------------------

RAW = [
    {"begin_time": 1200, "end_time": 3400, "text": "第二句。"},
    {"begin_time": 0, "end_time": 1100, "text": "第一句。"},
    {"begin_time": 3500, "end_time": None, "text": "未结束"},
    {"begin_time": 3600, "end_time": 4000, "text": "  "},
]


def test_parse_sentences_sorted_and_filtered():
    out = parse_sentences(RAW)
    assert [s["text"] for s in out] == ["第一句。", "第二句。"]
    assert out[1] == {"start_ms": 1200, "end_ms": 3400, "text": "第二句。"}


def test_sentences_to_srt():
    srt = sentences_to_srt(parse_sentences(RAW))
    assert "00:00:00,000 --> 00:00:01,100" in srt
    assert "00:00:01,200 --> 00:00:03,400" in srt


# -- ASR provider: budget, cache, ledger --------------------------------

def _asr(tmp_path, budget=1.0):
    return BailianAsrProvider(
        tmp_path / "acache", budget_cny=budget,
        ledger_path=tmp_path / "usage.json",
        recognize_fn=lambda pcm: RAW, duration_fn=lambda p: 60.0)


def test_asr_transcribe_records_and_caches(tmp_path):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"fake-audio-bytes")
    provider = _asr(tmp_path)
    out = provider.transcribe(str(audio))
    assert [s["text"] for s in out] == ["第一句。", "第二句。"]
    assert provider.transcribe(str(audio)) == out  # cache hit
    ledger = json.loads((tmp_path / "usage.json").read_text("utf-8"))
    assert len(ledger["entries"]) == 1
    assert ledger["entries"][0]["kind"] == "asr"
    assert ledger["entries"][0]["estimated_cny"] == pytest.approx(
        estimate_asr_cost_cny(60.0), abs=1e-6)


def test_asr_budget_reject(tmp_path):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"x")
    with pytest.raises(BudgetExceeded):
        _asr(tmp_path, budget=0.0).transcribe(str(audio))
