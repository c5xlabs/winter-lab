"""Reading a Claude Code stream-json transcript. Pure: text in, the driver's own terms out."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from core.values import json_objects
from modules.sessions.end_state import closing_text
from modules.sessions.harness import SessionSummary, ToolCall
from modules.sessions.markdown import fence

SPAWN_TOOLS = {"Agent", "Task", "subagent"}


def summarize(transcript: str) -> SessionSummary | None:
    """The session's closing. One that backgrounded a command is woken by its completion and closes once per wake; cost
    and usage in each are cumulative, but the turns count only its own segment, so they are summed."""
    closings = [e for e in json_objects(transcript) if e.get("type") == "result"]
    if not closings:
        return None
    last = closings[-1]
    return SessionSummary(
        result=closing_text([e.get("result") or "" for e in closings]),
        is_error=last.get("is_error"),
        cost_usd=last.get("total_cost_usd"),
        num_turns=sum(e.get("num_turns") or 0 for e in closings),
        segments=len(closings),
        permission_denials=len(last.get("permission_denials") or []),
        usage=last.get("usage"),
        model_usage=last.get("modelUsage"),
        subagents=sum(c.tool in ("Agent", "Task") for c in tool_calls(transcript)),
    )


def tool_calls(transcript: str) -> list[ToolCall]:
    """Every tool call in order, its subagents' included, each with what came back."""
    uses: list[tuple[dict, bool]] = []
    results: dict[str, str] = {}
    for event, item in _items(transcript):
        if item.get("type") == "tool_use" and event.get("type") == "assistant":
            uses.append((item, bool(event.get("parent_tool_use_id"))))
        elif item.get("type") == "tool_result":
            results[item.get("tool_use_id", "")] = _text(item.get("content"))
    return [
        ToolCall(i, use.get("name", ""), use.get("input") or {}, results.get(use.get("id", ""), ""), by_subagent)
        for i, (use, by_subagent) in enumerate(uses)
    ]


def lead_spawns(transcript: str) -> list[str]:
    calls = tool_calls(transcript)
    return [c.input.get("subagent_type") or "generic" for c in calls if c.tool in SPAWN_TOOLS and not c.by_subagent]


def session_id(transcript: str) -> str | None:
    return next((e.get("session_id") for e in json_objects(transcript) if _is_init(e)), None)


def markdown(transcript: str) -> str:
    """The session as markdown: thinking summaries, tool calls, results, and replies, in order, subagents' marked."""
    out = []
    for e in json_objects(transcript):
        kind = e.get("type")
        if _is_init(e):
            out.append(
                f"**init**: model `{e.get('model')}`, cwd `{e.get('cwd')}`\n\n"
                f"skills: {', '.join(e.get('skills', []))}\n\n"
            )
        elif kind == "result":
            out.append(
                f"---\n**result**: ${e.get('total_cost_usd') or 0:.2f}, {e.get('num_turns')} turns, "
                f"{(e.get('duration_ms') or 0) // 1000}s\n"
            )
        elif kind in ("assistant", "user"):
            by = " (subagent)" if e.get("parent_tool_use_id") else ""
            out += [_block(b, by) for b in (e.get("message") or {}).get("content") or [] if isinstance(b, dict)]
    return "".join(out)


def _block(b: dict, by: str) -> str:
    match b.get("type"):
        case "text":
            return f"### reply{by}\n\n{b['text']}\n\n"
        case "thinking":
            return f"### thinking{by}\n\n{b.get('thinking') or '(empty: thinking summaries were off)'}\n\n"
        case "tool_use":
            given = b.get("input") or {}
            return f"### tool call{by}: {b.get('name')}\n\n" + fence(
                given.get("command") or json.dumps(given, indent=1)
            )
        case "tool_result":
            return f"### tool result{by}\n\n" + fence(_text(b.get("content")))
    return ""


def _items(transcript: str) -> Iterator[tuple[dict, dict]]:
    for event in json_objects(transcript):
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for item in content if isinstance(content, list) else []:
            if isinstance(item, dict):
                yield event, item


def _is_init(event: dict) -> bool:
    return event.get("type") == "system" and event.get("subtype") == "init"


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") for c in content or [] if isinstance(c, dict))
