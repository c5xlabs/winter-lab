import json

from modules.sessions import claude_transcript
from modules.sessions.end_state import closing_text, end_state
from modules.sessions.pricing import price

DONE = 'Done.\n```json\n{"verdict": "pass"}\n```'


def stream(*events: dict) -> str:
    return "\n".join(map(json.dumps, events))


def used(tool: str, id_: str, parent: str | None = None, **given: str) -> dict:
    block = {"type": "tool_use", "id": id_, "name": tool, "input": given}
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [block]}}


def test_a_session_woken_after_its_end_state_keeps_it() -> None:
    assert end_state(closing_text([DONE, "The task finished."])) == {"verdict": "pass"}


def test_turns_add_up_over_wakes_and_cost_does_not() -> None:
    closings = [
        {"type": "result", "result": DONE, "num_turns": n, "total_cost_usd": c} for n, c in ((3, 0.1), (1, 0.2))
    ]
    summary = claude_transcript.summarize(stream(*closings))
    assert summary is not None
    assert (summary.num_turns, summary.cost_usd, summary.segments) == (4, 0.2, 2)


def test_a_session_that_never_closed_has_no_summary() -> None:
    assert claude_transcript.summarize(stream({"type": "system"}) + "\nnot json") is None


def test_calls_carry_their_results_and_whose_they_are() -> None:
    back = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "2", "content": "hi"}]}}
    text = stream(used("Agent", "1"), used("Read", "2", parent="1", file_path="a.md"), back)
    agent, read = claude_transcript.tool_calls(text)
    assert (read.result, read.by_subagent, agent.by_subagent) == ("hi", True, False)
    assert claude_transcript.lead_spawns(text) == ["generic"]


def test_a_model_without_a_price_makes_the_cost_partial() -> None:
    tokens = {"input": 1_000_000, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}
    prices = {"a": {"input": 2.0, "output": 1.0, "cache_read": 0.0, "cache_write": 0.0}}
    assert price({"a": tokens, "b": tokens}, prices) == (2.0, ["b"])
    assert price({"b": tokens}, prices) == (None, ["b"])
