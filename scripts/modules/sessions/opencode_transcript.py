"""Reading an OpenCode run: its JSON events, which carry only the top session, and the export of its session tree, one
`{"table": "session" | "message" | "part", "row": {…}}` a line. Pure: text in, the driver's own terms out."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from core.values import json_objects
from modules.sessions.end_state import closing_text, end_state
from modules.sessions.harness import SessionSummary, ToolCall
from modules.sessions.markdown import fence
from modules.sessions.opencode_store import SessionTokens
from modules.sessions.pricing import price

SPAWN_TOOLS = {"Agent", "Task", "subagent"}


def session_id(transcript: str) -> str | None:
    return next((e["sessionID"] for e in json_objects(transcript) if e.get("sessionID")), None)


def summarize(
    transcript: str, tokens: Sequence[SessionTokens], prices: Mapping[str, Mapping[str, float]]
) -> SessionSummary | None:
    """The run's closing. The events count only the top session's, so the tokens come from OpenCode's store, over that
    session and every one it spawned."""
    events = [e for e in json_objects(transcript) if e.get("sessionID")]
    if not events:
        return None
    text = closing_text([e["part"].get("text", "") for e in events if e.get("type") == "text"])
    usage: dict[str, dict[str, int]] = {}
    for session in tokens:
        total = usage.setdefault(session.model, dict.fromkeys(session.tokens, 0))
        for kind, n in session.tokens.items():
            total[kind] += n
    cost, unpriced = price(usage, prices)
    return SessionSummary(
        result=text,
        is_error=any(e.get("type") == "error" for e in events) and not end_state(text),
        cost_usd=cost,
        unpriced_models=unpriced,
        num_turns=sum(e.get("type") == "step_finish" for e in events),
        segments=1,
        model_usage=usage,
        subagents=len(tokens) - 1,
    )


def tool_calls(transcript: str, export: str) -> list[ToolCall]:
    """The top session's calls from its events, then every session's from the export."""
    calls = []
    for event in json_objects(transcript):
        if event.get("type") == "tool_use":
            part = event.get("part") or {}
            calls.append((part.get("tool"), part.get("state") or {}))
    for row in _tool_rows(export):
        data = row.get("data") or {}
        calls.append((data.get("name"), data.get("state") or {}))
    return [ToolCall(i, tool or "", state.get("input") or {}, _output(state)) for i, (tool, state) in enumerate(calls)]


def lead_spawns(export: str) -> list[str]:
    depth = {r["row"]["id"]: r["row"].get("depth") for r in json_objects(export) if r.get("table") == "session"}
    return [
        ((row.get("data") or {}).get("state") or {}).get("input", {}).get("agent") or "generic"
        for row in _tool_rows(export)
        if (row.get("data") or {}).get("name") in SPAWN_TOOLS and depth.get(row.get("session_id")) == 0
    ]


def markdown(export: str) -> str:
    """The run as markdown: the top session first, then each it spawned, with the agent and model each ran on."""
    rows = list(json_objects(export))
    if not rows:
        return "(empty OpenCode export)\n"
    return "".join(_session(r["row"], rows) for r in rows if r["table"] == "session")


def _session(session: dict, rows: list[dict]) -> str:
    mine = [r for r in rows if r["row"].get("session_id") == session["id"]]
    models = {
        (said.get("agent"), (said.get("model") or {}).get("id"))
        for r in mine
        if r["table"] == "message" and r["row"]["type"] == "assistant" and isinstance(said := r["row"]["data"], dict)
    }
    who = ", ".join(f"{agent or 'top'} on {model}" for agent, model in sorted(models, key=str))
    title = "## Session" if session["depth"] == 0 else "## Subagent session"
    out = [f"{title}: {session.get('title')} ({who})\n\n"]
    for r in mine:
        if r["table"] != "part":
            continue
        kind, data = r["row"]["type"], r["row"]["data"] if isinstance(r["row"]["data"], dict) else {}
        if kind == "reasoning" and data.get("text"):
            out.append(f"### thinking\n\n{data['text']}\n\n")
        elif kind == "text":
            out.append(f"### reply\n\n{data.get('text', '')}\n\n")
        elif kind == "tool":
            state = data.get("state") or {}
            out.append(f"### tool call: {data.get('name')}\n\n" + fence(json.dumps(state.get("input"), indent=1)))
            out.append("### tool result\n\n" + fence(_output(state)))
    return "".join(out)


def _tool_rows(export: str) -> list[dict]:
    return [r["row"] for r in json_objects(export) if r.get("table") == "part" and r["row"].get("type") == "tool"]


def _output(state: dict) -> str:
    said = "\n".join(x.get("text", "") for x in state.get("content") or [] if isinstance(x, dict))
    return said or str(state.get("output", ""))
