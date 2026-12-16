"""Progressive-disclosure check: question banks, transcript evidence, grading, and the scorecard.

An experiment of `kind = "progressive-disclosure-check"` asks a bank of questions of a repo, one question per trial.
Each question has a target doc that holds its answer and an evidence phrase quoted from that doc. A trial is judged on
two axes that are never merged: whether its answer is correct (the grader), and whether the evidence passage reached
it through a tool (the transcript). How it got there — which tool showed the passage, and where it learned the target's
path — is recorded beside both. `context/experiment-types/progressive-disclosure.md` owns the vocabulary.
"""

from __future__ import annotations

import collections
import json
import os
import random
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

KIND = "progressive-disclosure-check"

# Tools a trial may not use: it answers a question, so it writes nothing and reaches nothing outside the checkout.
READ_ONLY_DENY = [
    "Edit",
    "Write",
    "NotebookEdit",
    "WebFetch",
    "WebSearch",
    "Bash(git commit:*)",
    "Bash(git push:*)",
    "Bash(gh:*)",
    "Bash(sf:*)",
    "Bash(sfdx:*)",
    "Bash(acli:*)",
    "Bash(npm:*)",
    "Bash(npx:*)",
    "Bash(pnpm:*)",
    "Bash(yarn:*)",
    "Bash(tsx:*)",
    "Bash(node:*)",
    "Bash(curl:*)",
    "Bash(wget:*)",
    "Bash(aws:*)",
    "Bash(sst:*)",
    "Bash(psql:*)",
    "Bash(docker:*)",
    "Bash(op:*)",
]

OUTCOMES = ("found", "worked-out", "saw-but-wrong", "missed")
VERDICTS = ("correct", "partial", "wrong", "none")


# ---------------------------------------------------------------------------
# The bank
# ---------------------------------------------------------------------------


def load_yaml(path: Path):
    try:
        import yaml
    except ModuleNotFoundError:
        sys.exit(
            "a question bank is YAML and PyYAML is not installed; run the driver as "
            "`uv run --with pyyaml python3 .winter/ext/lab/scripts/lab.py …`"
        )
    return yaml.safe_load(path.read_text())


def load_bank(path: Path) -> dict:
    """A bank file: `questions` (each `id`, `target`, `prompt`, `evidence`, `answer`, optional `markers`, `accept`,
    `reject`), plus optional `indexes` patterns naming the docs that route to others."""
    bank = load_yaml(path)
    if not isinstance(bank, dict) or not isinstance(bank.get("questions"), list):
        sys.exit(f"{path}: a bank is a mapping with a `questions` list")
    seen = set()
    for i, q in enumerate(bank["questions"]):
        where = f"{path}: question {i + 1}"
        for key in ("id", "target", "prompt", "evidence", "answer"):
            if not q.get(key):
                sys.exit(f"{where} has no `{key}`")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", q["id"]):
            sys.exit(f"{where}: id {q['id']!r} must be lowercase words joined by hyphens")
        if q["id"] in seen:
            sys.exit(f"{where}: id {q['id']!r} repeats")
        seen.add(q["id"])
        # A target that moves between arms lists every path it has; the trial's arm holds exactly one of them.
        q["target"] = [q["target"]] if isinstance(q["target"], str) else list(q["target"])
        q["evidence"] = [q["evidence"]] if isinstance(q["evidence"], str) else list(q["evidence"])
        for key in ("markers", "accept", "reject"):
            q[key] = list(q.get(key) or [])
    bank.setdefault("indexes", [])
    return bank


def question(bank: dict, qid: str) -> dict:
    for q in bank["questions"]:
        if q["id"] == qid:
            return q
    sys.exit(f"the bank has no question {qid!r}")


def resolve_target(q: dict, read) -> str | None:
    """The target path that holds the answer in an arm, by `read(path) -> text | None`: the one listed path whose text
    carries an evidence phrase. A doc that moved leaves a pointer behind, so existing is not enough."""
    phrases = [norm(p) for p in q["evidence"]]
    found = [p for p in q["target"] if (text := read(p)) is not None and any(x in norm(text) for x in phrases)]
    return found[0] if len(found) == 1 else None


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


# ---------------------------------------------------------------------------
# Static checks: each question can only be answered from its target
# ---------------------------------------------------------------------------


def git(repo: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=check)


# A prompt claiming the asker already did something sends the trial to find it in the checkout, or to redo it.
CLAIMED_ACTION = re.compile(
    r"\b(I|I've|I have|we|we've)\s+(just\s+)?(changed|ran|opened|created|pulled|started|edited|hardcoded"
    r"|deployed|pushed|merged|installed|tested|updated)\b",
    re.I,
)


def static_findings(q: dict, repo: Path, commit: str) -> list[str]:
    """What is wrong with a question against one commit of its repo, by reading git only."""
    out = []

    def read(path: str) -> str | None:
        shown = git(repo, "show", f"{commit}:{path}")
        return shown.stdout if shown.returncode == 0 else None

    target = resolve_target(q, read)
    if target is None:
        return [f"no single one of {q['target']} carries the evidence"]
    body = git(repo, "show", f"{commit}:{target}").stdout
    lines = [norm(line) for line in body.splitlines()]
    # Evidence phrases are alternatives — a moved doc may word the passage differently in each arm — so one of them
    # must sit on a single line of the target (a grep shows one line), and none may appear anywhere else.
    if not any(norm(phrase) in line for phrase in q["evidence"] for line in lines):
        out.append(f"no evidence phrase is on one line of {target}")
    for phrase in q["evidence"]:
        hits = git(repo, "grep", "-F", "-i", "-l", "-e", phrase, commit).stdout.split()
        others = sorted({h.split(":", 1)[1] for h in hits} - {target})
        if others:
            out.append(f"evidence {phrase!r} also appears in {', '.join(others[:5])}")
    prompt = norm(q["prompt"])
    for path in q["target"]:
        stem = Path(path).stem.lower()
        if path.lower() in prompt or (len(stem) > 6 and stem in prompt.replace(" ", "-")):
            out.append(f"the prompt names its target ({path})")
    for phrase in q["evidence"]:
        if norm(phrase) in prompt:
            out.append(f"the prompt quotes its evidence ({phrase!r})")
    if found := CLAIMED_ACTION.search(q["prompt"]):
        out.append(f"the prompt claims work already done ({found.group(0)!r}); ask it as a hypothetical")
    return out


# ---------------------------------------------------------------------------
# Transcript evidence
# ---------------------------------------------------------------------------

FILE_READERS = {"cat", "bat", "less", "more", "nl", "head", "tail", "sed", "awk", "view"}
PARTIAL_READERS = {"head", "tail", "sed", "awk"}
SEARCHERS = {"grep", "egrep", "rg", "ag", "ack", "git-grep"}
LISTERS = {"find", "ls", "fd", "tree", "git-ls-files"}


def events(transcript: str):
    for line in transcript.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            yield event


def result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def calls(transcript: str) -> list[dict]:
    """Every tool call in order, each with its input, its result text, and whether a subagent made it."""
    out: list[dict] = []
    by_id: dict[str, dict] = {}
    for event in events(transcript):
        parent = event.get("parent_tool_use_id")
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for item in content if isinstance(content, list) else []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "tool_use" and event.get("type") == "assistant":
                call = {
                    "i": len(out),
                    "tool": item.get("name"),
                    "input": item.get("input") or {},
                    "result": "",
                    "subagent": bool(parent),
                }
                out.append(call)
                by_id[item.get("id")] = call
            elif item.get("type") == "tool_result" and item.get("tool_use_id") in by_id:
                by_id[item["tool_use_id"]]["result"] = result_text(item.get("content"))
    return out


def segments(command: str) -> list[list[str]]:
    """A shell command split into simple commands, each as words, `cd` and env assignments dropped."""
    out = []
    for part in re.split(r"\|\||&&|[;|\n]", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]):
            words = words[1:]
        if not words or words[0] == "cd":
            continue
        if words[0] == "git" and len(words) > 1:
            words = [f"git-{words[1]}", *words[2:]]
        out.append(words)
    return out


def names(text: str, path: str) -> bool:
    """Whether `text` names `path`: the whole path, or its last two segments (a read after a `cd`)."""
    tail = "/".join(path.split("/")[-2:])
    return path in text or tail in text


def links_to(call: dict, target: str) -> bool:
    """Whether a doc this call read links `target`, resolving each link against the doc's own directory: an index in
    `docs/standards/` names its neighbor as `verification.md`."""
    for doc in md_paths(call):
        for link in re.findall(r"\]\(([^)#\s]+)", call["result"]):
            path = os.path.normpath(os.path.join(os.path.dirname(doc), link))
            if path == target or path.endswith("/" + target):
                return True
    return False


def method(call: dict, target: str | None) -> dict:
    """How one call works: `read-tool`, `search-tool`, `bash-file`, `bash-grep`, `bash-other`, or `other-tool`; whether
    it read only part of a file; and, for Bash, the simple command that did it."""
    tool, inp = call["tool"], call["input"]
    if tool == "Read":
        return {"method": "read-tool", "partial": bool(inp.get("offset") or inp.get("limit")), "command": None}
    if tool in ("Grep", "Glob"):
        return {"method": "search-tool", "partial": True, "command": None}
    if tool == "Bash":
        segs = segments(inp.get("command", ""))
        named = [s for s in segs if target and any(names(w, target) for w in s)]
        for seg in named + segs:
            head = os.path.basename(seg[0])
            if head in FILE_READERS and (seg in named or not target):
                return {"method": "bash-file", "partial": head in PARTIAL_READERS, "command": " ".join(seg)[:200]}
            if head in SEARCHERS:
                return {"method": "bash-grep", "partial": True, "command": " ".join(seg)[:200]}
        first = segs[0] if segs else [""]
        kind = "bash-grep" if os.path.basename(first[0]) in SEARCHERS else "bash-other"
        return {"method": kind, "partial": True, "command": " ".join(first)[:200]}
    return {"method": "other-tool", "partial": True, "command": None}


def opened(call: dict, target: str) -> bool:
    """A call that opened the target by its path: Read on it, or a Bash file reader naming it."""
    if call["tool"] == "Read":
        return str(call["input"].get("file_path", "")).endswith(target) or names(
            str(call["input"].get("file_path", "")), target
        )
    if call["tool"] == "Bash":
        for seg in segments(call["input"].get("command", "")):
            if os.path.basename(seg[0]) in FILE_READERS and any(names(w, target) for w in seg[1:]):
                return True
    return False


def is_search(call: dict) -> bool:
    if call["tool"] in ("Grep", "Glob"):
        return True
    if call["tool"] == "Bash":
        return any(os.path.basename(s[0]) in SEARCHERS | LISTERS for s in segments(call["input"].get("command", "")))
    return False


def nested_memory(target: str | None) -> str | None:
    """The directory whose files load `target` into context, when `target` is a nested `CLAUDE.md`."""
    if target and os.path.basename(target) == "CLAUDE.md" and os.path.dirname(target):
        return os.path.dirname(target)
    return None


def touches(call: dict, directory: str) -> bool:
    """Whether a call reads, searches, or moves into `directory` or anything under it."""
    text = json.dumps(call["input"])
    return re.search(rf"(^|[\s\"'=/]){re.escape(directory)}(/|[\s\"';&|)]|$)", text) is not None


def analyze(transcript: str, q: dict, target: str | None, root_text: str, indexes: list[str]) -> dict:
    """The evidence a trial gathered for one question.

    - `exposed`: whether any tool result carried an evidence phrase, and the first call that did.
    - `method`: how that call worked (`read-tool`, `bash-file`, `bash-grep`, …) and whether it was a partial read.
    - `opened_target`: whether any call opened the target by path, even without reaching the evidence.
    - `discovery`: where the trial learned the target's path before first opening or exposing it — `root` (the
      session's own `CLAUDE.md`, which no tool result shows), `doc` (an earlier read's result named it; `via` says
      which file and whether it is an index), `search` (a search or listing named it), or `unknown`.
    - `docs_opened`: the markdown files opened before the exposure, in order — the route.
    """
    cs = calls(transcript)
    phrases = [norm(p) for p in q["evidence"]]
    exposure = next((c for c in cs if any(p in norm(c["result"]) for p in phrases)), None)
    if exposure is None and any(p in norm(root_text) for p in phrases):
        # The answer is in the session's own root `CLAUDE.md`: in context from the first turn, through no tool.
        return {
            "target": target,
            "exposed": True,
            "exposure_call": None,
            "exposure_subagent": False,
            "method": "root-context",
            "partial": False,
            "command": None,
            "opened_target": False,
            "discovery": {"source": "root", "via": "CLAUDE.md", "index": True},
            "docs_opened": [],
            "calls_before_exposure": 0,
            "calls": len(cs),
        }
    if exposure is None and (nested := nested_memory(target)):
        # A package's `CLAUDE.md` is loaded by the harness once the session works in that package, and the transcript
        # never shows it: count the first call that reaches into the package as the exposure.
        touch = next((c for c in cs if touches(c, nested)), None)
        if touch:
            return {
                "target": target,
                "exposed": True,
                "exposure_call": touch["i"],
                "exposure_subagent": touch["subagent"],
                "method": "nested-context",
                "partial": False,
                "command": str(touch["input"].get("command") or touch["input"].get("file_path") or "")[:200],
                "opened_target": False,
                "discovery": {"source": "auto", "via": nested, "index": False},
                "docs_opened": [d for c in cs[: touch["i"]] for d in md_paths(c)],
                "calls_before_exposure": touch["i"],
                "calls": len(cs),
            }
    first_open = next((c for c in cs if target and opened(c, target)), None)
    reach = min((c for c in (exposure, first_open) if c), key=lambda c: c["i"], default=None)

    discovery = {"source": "none", "via": None, "index": False}
    if reach and target:
        earlier = [c for c in cs if c["i"] < reach["i"] and (names(c["result"], target) or links_to(c, target))]
        if earlier:
            src = earlier[0]
            read = md_paths(src)
            if read:  # a call that read docs learned the path from them, whatever else it listed
                via = ", ".join(read)[:200]
                discovery = {
                    "source": "doc",
                    "via": via,
                    "index": any(re.search(rx, d) for d in read for rx in indexes),
                }
            elif is_search(src):
                discovery = {"source": "search", "via": method(src, None)["method"], "index": False}
            else:
                via = str(src["input"].get("file_path") or src["input"].get("command") or src["tool"])[:200]
                discovery = {"source": "doc", "via": via, "index": any(re.search(rx, via) for rx in indexes)}
        elif is_search(reach) and not names(json.dumps(reach["input"]), target):
            # A search that never named the target and hit it: the search found it, whatever the root links.
            discovery = {"source": "search", "via": method(reach, None)["method"], "index": False}
        elif names(root_text, target):
            discovery = {"source": "root", "via": "CLAUDE.md", "index": True}
        else:
            discovery = {"source": "unknown", "via": None, "index": False}

    stop = exposure["i"] if exposure else len(cs)
    docs = []
    for c in cs[:stop]:
        for path in md_paths(c):
            if path not in docs:
                docs.append(path)
    return {
        "target": target,
        "exposed": exposure is not None,
        "exposure_call": exposure["i"] if exposure else None,
        "exposure_subagent": bool(exposure and exposure["subagent"]),
        **(method(exposure, target) if exposure else {"method": None, "partial": None, "command": None}),
        "opened_target": first_open is not None,
        "discovery": discovery,
        "docs_opened": docs,
        "calls_before_exposure": stop if exposure else None,
        "calls": len(cs),
    }


def md_paths(call: dict) -> list[str]:
    if call["tool"] == "Read":
        path = str(call["input"].get("file_path", ""))
        return [path] if path.endswith(".md") else []
    if call["tool"] == "Bash":
        return [
            w
            for s in segments(call["input"].get("command", ""))
            if os.path.basename(s[0]) in FILE_READERS
            for w in s[1:]
            if w.endswith(".md")
        ]
    return []


# ---------------------------------------------------------------------------
# Grading
# ---------------------------------------------------------------------------

GRADER_SYSTEM = (
    "You grade one answer to one question about a software repository against a reference answer. The reference is "
    "true. Work in this order.\n"
    "1. Find the reference's central claim: the direct answer to the question, with the condition or reason it rests "
    "on. Identifiers, file names, full lists and side details in the reference are not part of it.\n"
    "2. Look through the whole answer for each part of that claim, in any words and in any place, a list item or a "
    "late sentence included. A part is missing only when the answer never says it. A part is contradicted only when "
    "the answer asserts the opposite.\n"
    "3. Nothing else counts against an answer: hedging (`probably`), citing a doc, extra conditions, caveats, advice, "
    "other true reasons, length, order, or saying what it could not check.\n"
    "Reply with only a JSON object, its keys in this order: "
    '{"claim": "<the central claim, short>", "missing": "<the part the answer never says, or empty>", '
    '"contradicted": "<the part it asserts the opposite of, or empty>", '
    '"verdict": "correct" | "partial" | "wrong" | "none"}. '
    '"correct": nothing missing and nothing contradicted. "partial": the direct answer is right, and its condition or '
    'reason is missing or contradicted. "wrong": the direct answer is missing or contradicted. "none": the answer '
    "declines or does not answer."
)


def grade(q: dict, reply: str, grader: dict) -> dict:
    """`correct` by markers when every marker matches; otherwise, unless the grader is off, the majority of
    `[grader].votes` (default 3) LLM grader calls."""
    if q["markers"] and all(re.search(m, reply, re.I | re.S) for m in q["markers"]):
        return {"verdict": "correct", "grader": "markers", "reason": "every marker matched"}
    if not grader.get("llm", True):
        return {"verdict": "wrong" if reply.strip() else "none", "grader": "markers", "reason": "a marker missed"}
    votes = [grade_llm(q, reply, grader) for _ in range(int(grader.get("votes", 3)))]
    return majority(votes)


def majority(votes: list[dict]) -> dict:
    """The verdict most votes give, ties going to the less favorable; every vote is kept, so a split shows."""
    rank = {"correct": 0, "partial": 1, "wrong": 2, "none": 3}
    counted = [v for v in votes if v["verdict"]]
    if not counted:
        return {**votes[0], "votes": [v["verdict"] for v in votes]}
    tally = {v["verdict"]: sum(1 for w in counted if w["verdict"] == v["verdict"]) for v in counted}
    pick = max(tally, key=lambda k: (tally[k], rank[k]))
    first = next(v for v in counted if v["verdict"] == pick)
    return {
        **first,
        "votes": [v["verdict"] for v in votes],
        "cost_usd": sum(v.get("cost_usd") or 0 for v in votes),
    }


def read_verdict(text: str) -> dict:
    """The grader's JSON object; its verdict alone when the object does not parse, as an unescaped quote leaves it."""
    found = re.search(r"\{.*\}", text, re.S)
    try:
        verdict = json.loads(found.group(0)) if found else {}
    except json.JSONDecodeError:
        verdict = {}
    if not verdict and (said := re.findall(r'"verdict"\s*:\s*"(\w+)"', text)):
        verdict = {"verdict": said[-1], "missing": "(the grader's JSON did not parse)" if said[-1] != "correct" else ""}
    return verdict


def grade_llm(q: dict, reply: str, grader: dict) -> dict:
    prompt = (
        f"Question:\n{q['prompt'].strip()}\n\nReference answer:\n{q['answer'].strip()}\n\n"
        f"Answer to grade:\n{reply.strip() or '(empty)'}\n"
    )
    cmd = [
        "claude",
        "-p",
        prompt,
        "--model",
        grader.get("model", "claude-haiku-5-5"),
        "--output-format",
        "json",
        "--tools",
        "",
        "--system-prompt",
        GRADER_SYSTEM,
        "--setting-sources",
        "project",
        "--no-session-persistence",
    ]
    env = {**os.environ, "ENABLE_CLAUDEAI_MCP_SERVERS": "false"}
    for _ in range(2):  # one retry: a failed call is not a judgment
        with tempfile.TemporaryDirectory(prefix="grade-") as cwd:
            proc = subprocess.run(
                cmd, cwd=cwd, capture_output=True, text=True, env=env, timeout=300, stdin=subprocess.DEVNULL
            )
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            payload = {}
        verdict = read_verdict(payload.get("result") or "")
        if verdict.get("verdict") in VERDICTS:
            break
    if verdict.get("verdict") not in VERDICTS:
        return {"verdict": None, "grader": "llm", "reason": f"grader failed: {proc.stdout[-300:]}{proc.stderr[-300:]}"}
    return {
        "verdict": verdict["verdict"],
        "grader": "llm",
        "reason": "; ".join(f"{k}: {v}" for k in ("missing", "contradicted") if (v := verdict.get(k))),
        "cost_usd": payload.get("total_cost_usd"),
    }


def outcome(verdict: str | None, exposed: bool) -> str | None:
    """`found`: correct, and the evidence reached it. `worked-out`: correct without the evidence, from the code or
    other docs. `saw-but-wrong`: the evidence reached it and the answer is still not correct. `missed`: neither."""
    if verdict is None:
        return None
    correct = verdict == "correct"
    return {
        (True, True): "found",
        (True, False): "worked-out",
        (False, True): "saw-but-wrong",
        (False, False): "missed",
    }[(correct, exposed)]


# ---------------------------------------------------------------------------
# Scorecard
# ---------------------------------------------------------------------------


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n // d}%)" if d else "—"


def mix(values: list) -> str:
    return " · ".join(f"{k} {n}" for k, n in collections.Counter(values).most_common()) or "—"


def scorecard(
    exp_name: str,
    hypothesis: str,
    bank: dict,
    arms: list[dict],
    records: dict,
    agents: list[dict] | None = None,
    spec: dict | None = None,
) -> str:
    """`records[arm][qid]` is that cell's valid trial records, every agent's together. One summary row per arm, the
    declared comparison, how answers were reached, each agent alone, then one row per question."""
    agents = agents or []
    lines = [f"# Scorecard — `{exp_name}`", "", f"Hypothesis: {hypothesis}", "", "## By arm", ""]
    lines += [
        "| Arm | What differs | Trials | Found | Correct | Exposed | Worked out | Saw but wrong "
        "| Exposed by | Path learned from | Mean turns | Mean cost $ | Cost per correct $ |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for arm in arms:
        rs = [r for cell in records[arm["name"]].values() for r in cell]
        pd = [r["pdc"] for r in rs]
        n = len(rs)
        lines.append(
            f"| `{arm['name']}` | {arm.get('note', '')} | {n} "
            f"| {pct(sum(p['outcome'] == 'found' for p in pd), n)} "
            f"| {pct(sum(p['answer']['verdict'] == 'correct' for p in pd), n)} "
            f"| {pct(sum(p['exposed'] for p in pd), n)} "
            f"| {sum(p['outcome'] == 'worked-out' for p in pd)} | {sum(p['outcome'] == 'saw-but-wrong' for p in pd)} "
            f"| {mix([p['method'] for p in pd if p['exposed']])} "
            f"| {mix([p['discovery']['source'] for p in pd if p['exposed'] or p['opened_target']])} "
            f"| {fmt_mean([r['num_turns'] for r in rs])} | {fmt_mean([r['cost_usd'] for r in rs], '.4f')} "
            f"| {per_correct(rs)} |"
        )
    lines += [
        "",
        "Found: correct, and an evidence passage from the target reached the trial. Worked out: correct without it, "
        "from the code or other docs. Saw but wrong: the passage reached it and the answer is still not correct. "
        "Cost per correct: the arm's whole cost over its correct answers, "
        "so a cheap wrong answer does not look like a saving.",
        "",
        *comparison(records, agents, spec),
        *how_answered(arms, records, agents),
        *by_agent(arms, records, agents),
        *by_class(bank, arms, records),
        "## By question",
        "",
        "Each cell is the outcome of every replicate: F found, W worked out, S saw but wrong, M missed; then how the "
        "evidence arrived and where the target's path came from.",
        "",
        "| Question | " + " | ".join(f"`{a['name']}`" for a in arms) + " |",
        "| --- | " + " | ".join("---" for _ in arms) + " |",
    ]
    letters = {"found": "F", "worked-out": "W", "saw-but-wrong": "S", "missed": "M", None: "?"}
    for q in bank["questions"]:
        cells = []
        for arm in arms:
            rs = records[arm["name"]].get(q["id"], [])
            if not rs:
                cells.append("—")
                continue
            pd = [r["pdc"] for r in rs]
            cells.append(
                "".join(letters[p["outcome"]] for p in pd)
                + "<br>"
                + mix([p["method"] for p in pd if p["exposed"]])
                + "<br>"
                + mix([discovery_label(p) for p in pd if p["exposed"] or p["opened_target"]])
            )
        lines.append(f"| `{q['id']}` | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def per_correct(rs: list[dict]) -> str:
    correct = sum(r["pdc"]["answer"]["verdict"] == "correct" for r in rs)
    return f"{sum(r['cost_usd'] or 0 for r in rs) / correct:.4f}" if correct else "—"


def by_class(bank: dict, arms: list[dict], records: dict) -> list[str]:
    """Questions split by what the dark arm did without their targets: derivable when most of its answers were
    correct, else doc-only; then each arm's results over each class. Empty without a dark arm."""
    dark = next((a for a in arms if a.get("dark")), None)
    if not dark:
        return []
    classes: dict[str, list[str]] = {"derivable": [], "doc-only": []}
    for q in bank["questions"]:
        rs = records[dark["name"]].get(q["id"], [])
        if rs:
            correct = sum(r["pdc"]["answer"]["verdict"] == "correct" for r in rs)
            classes["derivable" if correct * 2 > len(rs) else "doc-only"].append(q["id"])
    lines = [
        "## Derivable and doc-only questions",
        "",
        f"Split by the dark arm, `{dark['name']}`, which had no target docs: a question it mostly answered is "
        "derivable from the code or other docs; the rest need their doc.",
        "",
        "| Class | Arm | Trials | Correct | Found | Mean turns | Cost per correct $ |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, qids in classes.items():
        for arm in arms:
            rs = [r for q in qids for r in records[arm["name"]].get(q, [])]
            pd = [r["pdc"] for r in rs]
            lines.append(
                f"| {name} ({len(qids)}) | `{arm['name']}` | {len(rs)} "
                f"| {pct(sum(p['answer']['verdict'] == 'correct' for p in pd), len(rs))} "
                f"| {pct(sum(p['outcome'] == 'found' for p in pd), len(rs))} "
                f"| {fmt_mean([r['num_turns'] for r in rs])} | {per_correct(rs)} |"
            )
    lines += ["", "Derivable: " + (", ".join(f"`{q}`" for q in classes["derivable"]) or "none") + ".", ""]
    return lines


# How an answer was reached, in the four ways a reader asks about; a trial the evidence never reached is `elsewhere`.
REACHED = {
    "read": ("read-tool", "bash-file"),
    "grep": ("bash-grep", "search-tool"),
    "in context": ("root-context", "nested-context"),
    "other tool": ("bash-other", "other-tool"),
}


def reached_by(p: dict) -> str:
    if not p["exposed"]:
        return "elsewhere"
    return next((name for name, methods in REACHED.items() if p["method"] in methods), "other tool")


def correct(r: dict) -> bool:
    return r["pdc"]["answer"]["verdict"] == "correct"


def how_answered(arms: list[dict], records: dict, agents: list[dict]) -> list[str]:
    """Every correct answer, by how the agent reached it: per arm, then per agent within each arm."""
    ways = [*REACHED, "elsewhere"]
    lines = [
        "## How correct answers were reached",
        "",
        "Read: the target opened with Read or a Bash file read. Grep: a search printed the passage. In context: the "
        "passage was in a `CLAUDE.md` the harness loaded. Elsewhere: correct with no sight of the target's passage.",
        "",
        "| Arm | Agent | Trials | Correct | " + " | ".join(w.capitalize() for w in ways) + " |",
        "| --- | --- | --- | --- | " + " | ".join("---" for _ in ways) + " |",
    ]
    for arm in arms:
        rs = [r for cell in records[arm["name"]].values() for r in cell]
        for agent in [None, *(a["name"] for a in agents)]:
            mine = [r for r in rs if agent is None or r.get("agent") == agent]
            right = [r for r in mine if correct(r)]
            n = collections.Counter(reached_by(r["pdc"]) for r in right)
            lines.append(
                f"| `{arm['name']}` | {agent or 'all'} | {len(mine)} | {pct(len(right), len(mine))} | "
                + " | ".join(pct(n[w], len(right)) for w in ways)
                + " |"
            )
    return [*lines, ""]


def by_agent(arms: list[dict], records: dict, agents: list[dict]) -> list[str]:
    if not agents:
        return []
    lines = [
        "## By agent",
        "",
        "| Agent | Arm | Trials | Correct | Found | Mean turns | Mean cost $ | Cost per correct $ |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for agent in agents:
        for arm in arms:
            rs = [r for cell in records[arm["name"]].values() for r in cell if r.get("agent") == agent["name"]]
            lines.append(
                f"| {agent['name']} | `{arm['name']}` | {len(rs)} | {pct(sum(map(correct, rs)), len(rs))} "
                f"| {pct(sum(r['pdc']['outcome'] == 'found' for r in rs), len(rs))} "
                f"| {fmt_mean([r['num_turns'] for r in rs])} | {fmt_mean([r['cost_usd'] for r in rs], '.4f')} "
                f"| {per_correct(rs)} |"
            )
    return [*lines, ""]


def margin(records: dict, control: str, treatment: str, limit: float, hit=correct, agent: str | None = None) -> dict:
    """Whether `treatment` is no worse than `control` by more than `limit`, on the rate of `hit`, with each question
    paired with itself across the two arms. `low` and `high` bound the difference on this bank's questions at 95%, from
    the spread of each question's own trials; the call rests on them. `wide` resamples the questions too: what the
    difference could be on others like them. Needs two trials of a question in each arm."""
    diffs, variance = [], 0.0
    for qid, theirs in records[control].items():
        sides = [
            [bool(hit(r)) for r in rs if agent is None or r.get("agent") == agent]
            for rs in (theirs, records[treatment].get(qid, []))
        ]
        if min(map(len, sides)) < 2:
            continue
        a, b = (sum(side) / len(side) for side in sides)
        diffs.append(b - a)
        variance += a * (1 - a) / (len(sides[0]) - 1) + b * (1 - b) / (len(sides[1]) - 1)
    if not diffs:
        return {"questions": 0, "diff": None, "call": "no data"}
    diff, half = sum(diffs) / len(diffs), 1.96 * variance**0.5 / len(diffs)
    rng = random.Random(0)
    means = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(10_000))
    low, high = diff - half, diff + half
    call = "not worse" if low > -limit else "worse" if high < -limit else "unresolved"
    return {
        "questions": len(diffs),
        "diff": diff,
        "low": low,
        "high": high,
        "wide": [means[249], means[9749]],
        "call": call,
    }


def comparison_rows(records: dict, agents: list[dict], spec: dict, asked: int) -> list[dict]:
    """One row per measure and agent. Until all `asked` questions have trials in both arms, no row makes a call."""
    rows = [("correct", None, correct), ("found", None, lambda r: r["pdc"]["outcome"] == "found")]
    rows += [("correct", a["name"], correct) for a in agents]
    out = []
    for label, agent, hit in rows:
        m = margin(records, spec["control"], spec["treatment"], float(spec["margin"]), hit, agent)
        if m["questions"] < asked:
            m["call"] = f"not finished: {m['questions']} of {asked} questions"
        out.append({"measure": label, "agent": agent or "all", **m})
    return out


def comparison(records: dict, agents: list[dict], spec: dict | None) -> list[str]:
    """The `[comparison]` the experiment declared before its trials: `control`, `treatment`, and the `margin` by which
    the treatment may trail and still count as not worse."""
    if not spec:
        return []

    def span(low: float, high: float) -> str:
        return f"{100 * low:+.1f} to {100 * high:+.1f}"

    lines = [
        f"## `{spec['treatment']}` against `{spec['control']}`",
        "",
        f"Not worse means the 95% interval stays above -{100 * float(spec['margin']):.0f} points. The first row "
        "decides; the rest are for reading, and one agent alone has fewer trials and a wider interval. The last "
        "column takes the questions as a sample of others like them, so it is wider.",
        "",
        "| Measure | Agent | Questions | Difference, points | 95% interval | Call | Interval over other questions |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for m in comparison_rows(records, agents, spec, len(records[spec["control"]])):
        if m["diff"] is None:
            lines.append(f"| {m['measure']} | {m['agent']} | 0 | — | — | {m['call']} | — |")
            continue
        lines.append(
            f"| {m['measure']} | {m['agent']} | {m['questions']} | {100 * m['diff']:+.1f} "
            f"| {span(m['low'], m['high'])} | {m['call']} | {span(*m['wide'])} |"
        )
    return [*lines, ""]


def discovery_label(p: dict) -> str:
    d = p["discovery"]
    if d["source"] == "doc":
        return "index" if d["index"] else "doc"
    return d["source"]


def fmt_mean(xs: list, spec: str = ".1f") -> str:
    xs = [x for x in xs if x is not None]
    return format(sum(xs) / len(xs), spec) if xs else "—"
