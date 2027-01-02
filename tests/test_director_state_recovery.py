"""Regression for an out-of-state model tool choice after two approved drafts."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.director import drive
from app.director_tools import server


@pytest.mark.parametrize("rejected", ["write_storyboard", "unregistered_tool"])
def test_two_drafts_invalid_choice_recovers_only_to_feasible_render(tmp_path, rejected):
    job = dict(id="test", topic="椭圆", duration=80, draft=False)
    (tmp_path / "status.json").write_text(json.dumps(job), encoding="utf8")
    mcp = server(tmp_path)
    called = []

    class Session:
        async def initialize(self):
            pass

        async def list_tools(self):
            return SimpleNamespace(tools=await mcp.list_tools())

        async def call_tool(self, name, args, **kwargs):
            called.append((name, args))
            return SimpleNamespace(isError=False, structuredContent={
                "take": 1, "selected": args.get("take"), "approved": True
            })

    actions = iter([
        ("plan_lesson", {"preset": "paper", "objective": "理解椭圆"}),
        ("write_storyboard", {}),
        ("inspect_storyboard", {}),
        ("write_storyboard", {"adjustment": "压缩时长"}),
        ("inspect_storyboard", {}),
        (rejected, {"adjustment": "不允许再次生成"}),
        ("evaluate_video", {}),
        ("finish", {"take": 1}),
    ])
    choices = []

    async def choose(messages, tools, ledger):
        name, args = next(actions)
        choices.append(name)
        offered = {t["function"]["name"] for t in tools}
        if len(choices) == 6:
            assert offered == {"render_video"}
        else:
            assert name in offered
        return dict(id=f"call_{len(choices)}", type="function",
                    function=dict(name=name, arguments=json.dumps(args))), 0

    assert asyncio.run(drive(Session(), job, tmp_path, choose))["selected"] == 1
    assert [name for name, _ in called] == [
        "plan_lesson", "write_storyboard", "inspect_storyboard",
        "write_storyboard", "inspect_storyboard", "render_video",
        "evaluate_video", "finish",
    ]
    assert called[5][1] == {}
    trace = json.loads((tmp_path / "director.json").read_text(encoding="utf8"))["steps"]
    assert trace[5]["tool"] == "render_video"
    assert trace[5]["routing"] == "validated_single_action"
    assert trace[5]["rejected_tool"] == (rejected if rejected == "write_storyboard" else "unregistered")
    assert len(choices) == 8


def test_invalid_model_tool_without_unique_safe_action_is_rejected(tmp_path):
    job = dict(id="test", topic="椭圆", draft=False)
    (tmp_path / "status.json").write_text(json.dumps(job), encoding="utf8")
    mcp = server(tmp_path)

    class Session:
        async def initialize(self):
            pass

        async def list_tools(self):
            return SimpleNamespace(tools=await mcp.list_tools())

        async def call_tool(self, name, args, **kwargs):
            pytest.fail("must not execute the unregistered model choice")

    async def choose(messages, tools, ledger):
        return dict(id="bad", type="function",
                    function=dict(name="render_video", arguments="{}")), 0

    with pytest.raises(ValueError, match="工具不在当前任务允许范围"):
        asyncio.run(drive(Session(), job, tmp_path, choose))
