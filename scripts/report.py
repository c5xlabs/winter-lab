#!/usr/bin/env python3
"""Build a lab report's numbers: read an experiment's records and verdict, write `data.json`, and fill the figures of
`report.html`. The first run lays the page out from `report-template.html`; later runs refresh only the figures, so
the prose survives a rerun of the experiment. Standard library only; reads the experiment, writes only to the report
folder."""

from __future__ import annotations

import argparse
import collections
import datetime
import html
import json
import re
import sys
import tomllib
from pathlib import Path

import lab
import pdc  # the driver's own definitions, so the report cannot count differently from the scorecard

HERE = Path(__file__).resolve().parent
PDC = "progressive-disclosure-check"
# The records' outcome keys, best first, and what a reader sees: a mark, a name, and what it means. A partly right
# answer counts as wrong.
OUTCOMES = {
    "found": ("✓", "Found it", "right, and it saw the doc"),
    "worked-out": ("✓", "Worked it out", "right, without seeing the doc"),
    "saw-but-wrong": ("✗", "Saw it, still wrong", "saw the doc, and the answer is wrong"),
    "missed": ("✗", "Missed it", "wrong, and never saw the doc"),
}
RIGHT = ("found", "worked-out")
CLASSES = {"doc-only": "Questions that need the doc", "derivable": "Questions answerable without it"}
MEASURES = {"correct": "Right", "found": OUTCOMES["found"][1]}
# Plain words for the driver's labels. A label missing here still prints, without them.
GLOSS = {
    "read-tool": "the Read tool",
    "bash-file": "a Bash read of the file",
    "bash-grep": "a Bash search that printed the line",
    "bash-other": "another Bash command",
    "search-tool": "the Grep or Glob tool",
    "other-tool": "another tool",
    "root-context": "stated in the root CLAUDE.md",
    "nested-context": "a package CLAUDE.md the harness loaded",
    "root": "the root CLAUDE.md names it",
    "index": "a routing doc named it",
    "doc": "another doc named it",
    "search": "a search or listing named it",
    "auto": "loaded by the harness, never looked up",
    "unknown": "no earlier output named it",
    "none": "the trial never met its path",
}
# Factors the driver acts on. Two arms that differ in one are not twins, whatever their fingerprints say.
SETTINGS = {"harness", "model", "effort", "scenario"}


def dollars(x: float) -> str:
    """Two decimals, or four for the fractions of a cent a question trial costs."""
    return f"${x:.2f}" if abs(x) >= 0.1 else f"${x:.4f}"


METRICS = (("cost", "Cost", dollars), ("steps", "Turns", "{:.1f}".format), ("seconds", "Seconds", "{:.0f}".format))
# Each kind's figures, in reading order, with the heading each starts from. The main ones carry the argument, each
# under the finding it supports; the rest go to the appendix.
MAIN = {
    PDC: [
        ("outcomes", "Did agents find the answer?"),
        ("comparison", "Is the change worse?"),
        ("reached", "How right answers were reached"),
        ("tradeoff", "What each version costs"),
    ],
    "compare": [
        ("outcomes", "Outcome per arm"),
        ("drift", "Difference from the control, against the A/A twin's drift"),
        ("cost", "Cost, turns, and time per trial"),
    ],
}
APPENDIX = {
    PDC: [
        ("outcomes-doc-only", "Only the questions that need the doc"),
        ("agents", "Each agent on its own"),
        ("reached-agents", "How each agent reached its right answers"),
        ("discovery", "How the agent found the doc"),
        ("method", "How the agent saw the passage"),
        ("classes", "What the docs save"),
        ("pairs", "Questions each arm got right more or less often than the control"),
        ("cost", "Cost, turns, and time per trial"),
        ("matrix", "Every question"),
    ],
    "compare": [("trials", "Every trial")],
}


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def pct(n: int, of: int) -> str:
    return f"{100 * n / of:.0f}%" if of else "—"


def mean(xs: list) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


def verdict_rows(text: str) -> dict[str, dict[str, str]]:
    """The verdict's per-arm table, by arm name, whatever columns the driver gave it."""
    rows = [[c.strip() for c in line.strip().strip("|").split(" | ")] for line in text.splitlines() if line[:2] == "| "]
    if not rows or rows[0][0] != "Arm":
        sys.exit("results/verdict.md does not start with a per-arm table; run `lab.py verdict` first")
    table: dict[str, dict[str, str]] = {}
    for row in rows[2:]:
        if not re.fullmatch(r"`[^`]+`", row[0]) or len(row) != len(rows[0]) or row[0].strip("`") in table:
            break
        table[row[0].strip("`")] = dict(zip(rows[0], row, strict=True))
    return table


def is_valid(r: dict, kind: str, judge: str | None) -> bool:
    """The driver's own test for a trial that counts."""
    if r["is_error"] or r["tampered"] or r.get("leaks"):
        return False
    if kind == PDC:
        return bool((r.get("result") or "").strip())
    return r["end_state"] is not None and (judge != "tests" or bool(r.get("graded")))


def discovery(p: dict) -> str:
    d = p["discovery"]
    return "index" if d["source"] == "doc" and d["index"] else d["source"]


def classify(dark: list[dict] | None) -> str | None:
    """The scorecard's split: derivable when the dark arm, without the target, mostly answered correctly."""
    if not dark:
        return None
    return "derivable" if 2 * sum(c["answer"] == "correct" for c in dark) > len(dark) else "doc-only"


def add_wording(questions: list[dict], exp: Path, bank: dict) -> None:
    """Each question as its trials were asked it, from a stored prompt; its answer and docs from the bank."""
    known = {q["id"]: q for q in bank["questions"]}
    for q in questions:
        if q["id"] not in known:
            sys.exit(f"question {q['id']} has records and is not in the bank")
        asked = {p.read_text().strip() for p in (exp / "results").glob(f"**/{q['id']}/*.prompt.md")}
        if len(asked) > 1:
            sys.exit(f"question {q['id']} was asked in {len(asked)} different wordings; its trials cannot be pooled")
        source = known[q["id"]]
        q |= {
            "prompt": asked.pop() if asked else source["prompt"],
            "answer": source["answer"],
            "docs": source["target"],
        }


def role_of(arm: dict, control: dict, prints: dict[str, str], factors: list[str]) -> str:
    if arm.get("dark"):
        return "dark"
    if arm is control:
        return "control"
    skip = {"name", "note", "replicates", *(set(factors) - SETTINGS)}
    same = {k: v for k, v in arm.items() if k not in skip} == {k: v for k, v in control.items() if k not in skip}
    print_ = prints.get(arm["name"])
    return "twin" if same and print_ and print_ == prints.get(control["name"]) else "treatment"


def collect(exp: Path) -> dict:
    cfg = tomllib.loads((exp / "experiment.toml").read_text())
    kind, factors, results = cfg.get("kind", "compare"), cfg.get("factors") or [], exp / "results"
    judge = cfg.get("judge", {}).get("kind")
    if not (results / "verdict.md").exists():
        sys.exit(f"{exp.name} has no results/verdict.md; run `lab.py verdict {exp.name}` first")
    verdict = verdict_rows((results / "verdict.md").read_text())
    prints = {p.stem[4:]: json.loads(p.read_text()).get("fingerprint") for p in results.glob("arm-*.json")}
    records = collections.defaultdict(list)
    for path in results.rglob("*.json"):
        if re.fullmatch(r"r?\d+", path.stem):
            r = json.loads(path.read_text())
            records[r["arm"]].append(r)
    control = next(a for a in cfg["arm"] if not a.get("dark"))
    arms, cells = [], collections.defaultdict(dict)
    for a in cfg["arm"]:
        name = a["name"]
        rs = sorted(records[name], key=lambda r: (r.get("question") or "", r["replicate"]))
        ok = [r for r in rs if is_valid(r, kind, judge)]
        row = verdict.get(name, {})
        arm = {
            "name": name,
            "label": "no docs" if a.get("dark") else " / ".join(str(a[f]) for f in factors if f in a) or name,
            "note": a.get("note", ""),
            "role": role_of(a, control, prints, factors),
            "trials": len(rs),
            "valid": len(ok),
            "models": sorted({m for r in rs for m in r.get("models") or []}),
            "latch": dict(collections.Counter(r.get("atis_latch") or "empty" for r in ok)),
            "unpriced": sorted({m for r in ok for m in r.get("unpriced_models") or []}),
            "cost": [r["cost_usd"] for r in ok],
            "steps": [r["num_turns"] for r in ok],
            "seconds": [r["duration_s"] for r in ok],
            "verdict": row,
        }
        if kind == PDC:
            ps = [r["pdc"] for r in ok]
            arm["outcomes"] = {o: sum(p["outcome"] == o for p in ps) for o in OUTCOMES}
            arm["method"] = dict(collections.Counter(p["method"] for p in ps if p["exposed"]).most_common())
            arm["discovery"] = dict(
                collections.Counter(discovery(p) for p in ps if p["exposed"] or p["opened_target"]).most_common()
            )
            arm["headline"] = {"label": "right", "n": sum(arm["outcomes"][o] for o in RIGHT), "of": len(ok)}
            arm["split_votes"] = [r["question"] for r in ok if len(set(r["pdc"]["answer"].get("votes") or [])) > 1]
            for r in ok:
                p = r["pdc"]
                cells[r["question"]].setdefault(name, []).append(
                    {"agent": r.get("agent"), "replicate": r["replicate"], "outcome": p["outcome"],
                     "answer": p["answer"]["verdict"], "method": p["method"], "discovery": discovery(p),
                     "cost": r["cost_usd"], "turns": r["num_turns"]}
                )  # fmt: skip
            said = row.get("Found", "").split(" ")[0]
            agrees = said == f"{arm['outcomes']['found']}/{len(ok)}" or (said in ("", "—") and not ok)
        else:
            column = next((c for c in row if c.startswith(("Caught", "Fixed"))), None)
            found = re.match(r"(\d+)/(\d+)", row.get(column or "", ""))
            n, of = map(int, found.groups()) if found else (0, 0)
            arm["headline"] = {"label": (column or "judged").split(" (")[0].lower(), "n": n, "of": of}
            arm["records"] = [
                {"replicate": r["replicate"], "valid": is_valid(r, kind, judge), "reached": r.get("reached") or [],
                 "fixed": (r.get("graded") or {}).get("fixed"), "cost": r["cost_usd"], "steps": r["num_turns"],
                 "seconds": r["duration_s"], "models": r.get("models") or []}
                for r in rs
            ]  # fmt: skip
            agrees = row.get("Valid") == str(len(ok))
        if not agrees:
            sys.exit(f"arm {name}: results/verdict.md and the records disagree; run `lab.py verdict {exp.name}`")
        arms.append(arm)
    data = {
        # A copy of an experiment keeps its name in its records, whatever its folder is called.
        "experiment": next((r["experiment"] for rs in records.values() for r in rs), exp.name),
        "kind": kind,
        "hypothesis": cfg.get("hypothesis", ""),
        "built": datetime.date.today().isoformat(),
        "replicates": cfg.get("replicates"),
        "arms": arms,
    }
    if kind == PDC:
        dark = next((a["name"] for a in arms if a["role"] == "dark"), None)
        base = next(a["name"] for a in arms if a["role"] == "control")
        data["questions"] = [{"id": q, "class": classify(by.get(dark)), "cells": by} for q, by in sorted(cells.items())]
        driver = lab.Experiment(exp.name)
        asked = len(driver.bank["questions"])
        data |= {"asked": asked, "bench": driver.cfg["bench"]["repo"]}
        add_wording(data["questions"], exp, driver.bank)
        doc_only = [q for q in data["questions"] if q["class"] == "doc-only"]
        agents, spec = cfg.get("agent", []), cfg.get("comparison")
        valid = {
            a["name"]: {
                q["id"]: [r for r in records[a["name"]] if r["question"] == q["id"] and is_valid(r, kind, judge)]
                for q in data["questions"]
            }
            for a in arms
        }
        data["comparison"] = spec and {**spec, "rows": pdc.comparison_rows(valid, agents, spec, asked)}
        tries = sum(g["replicates"] for g in agents) or cfg.get("replicates") or 1
        data["planned"] = asked * tries  # trials per arm, once the run is finished
        data["agents"] = [{k: g.get(k) for k in ("name", "model", "effort", "replicates")} for g in agents]
        for arm in arms:
            every = [r for rs in valid[arm["name"]].values() for r in rs]
            arm["reached"] = dict.fromkeys((*pdc.REACHED, "elsewhere"), 0)
            for r in filter(pdc.correct, every):
                arm["reached"][pdc.reached_by(r["pdc"])] += 1
            arm["root_chars"] = root_chars(driver, arm["name"])
            arm["agents"] = {}
            for g in agents:
                mine = [r for r in every if r.get("agent") == g["name"]]
                right = [r for r in mine if pdc.correct(r)]
                arm["agents"][g["name"]] = {
                    "trials": len(mine),
                    "correct": len(right),
                    "found": sum(r["pdc"]["outcome"] == "found" for r in mine),
                    "reached": dict(collections.Counter(pdc.reached_by(r["pdc"]) for r in right)),
                    "outcomes": {o: sum(r["pdc"]["outcome"] == o for r in mine) for o in OUTCOMES},
                    "turns": mean([r["num_turns"] for r in mine]),
                    "cost": mean([r["cost_usd"] for r in mine]),
                    "cost_per_correct": sum(r["cost_usd"] or 0 for r in mine) / len(right) if right else None,
                }
        for arm in arms:
            arm["classes"] = {}
            for name in ("doc-only", "derivable"):
                kept = [c for q in data["questions"] if q["class"] == name for c in q["cells"].get(arm["name"], [])]
                right = sum(c["answer"] == "correct" for c in kept)
                arm["classes"][name] = {
                    "trials": len(kept),
                    "correct": right,
                    "outcomes": {o: sum(c["outcome"] == o for c in kept) for o in OUTCOMES},
                    "turns": mean([c["turns"] for c in kept]),
                    "cost_per_correct": sum(c["cost"] or 0 for c in kept) / right if right else None,
                }
            if arm["role"] in ("control", "dark"):
                continue
            arm["pairs"] = {}
            for scope, qs in (("all", data["questions"]), ("doc-only", doc_only)):
                won, lost, same = [], [], 0
                for q in qs:
                    mine, theirs = (mean([c["outcome"] in RIGHT for c in q["cells"].get(n, [])])
                                    for n in (arm["name"], base))  # fmt: skip
                    if mine is None or theirs is None:
                        continue
                    if mine == theirs:
                        same += 1
                    else:
                        (won if mine > theirs else lost).append(q["id"])
                arm["pairs"][scope] = {"won": won, "lost": lost, "same": same}
        data["matched"] = matched(data, base)
        data["example"] = example(data, cfg.get("report", {}), exp)
    return data


def partial(d: dict) -> bool:
    return d["kind"] == PDC and any(a["valid"] < d["planned"] for a in d["arms"])


def matched(data: dict, base: str) -> list[dict]:
    """Each arm beside the control on only the tries both have: same question, agent, and replicate. Until a run is
    finished, this is the fair comparison, since what is missing differs from arm to arm."""
    out = []
    for a in data["arms"]:
        if a["name"] == base:
            continue
        pairs = []
        for q in data["questions"]:
            mine, theirs = (
                {(c["agent"], c["replicate"]): c["outcome"] in RIGHT for c in q["cells"].get(n, [])}
                for n in (a["name"], base)
            )
            pairs += [(mine[k], theirs[k], q["id"]) for k in mine.keys() & theirs.keys()]
        out.append({
            "arm": a["name"], "label": a["label"], "pairs": len(pairs), "questions": len({p[2] for p in pairs}),
            "right": sum(p[0] for p in pairs), "control": sum(p[1] for p in pairs),
            "only_control": sum(p[1] and not p[0] for p in pairs), "only_arm": sum(p[0] and not p[1] for p in pairs),
        })  # fmt: skip
    return out


def root_chars(driver: lab.Experiment, arm: str) -> int:
    """The size of the arm's root CLAUDE.md, which every session loads before it is asked anything."""
    if "CLAUDE.md" in driver.removed(arm):
        return 0
    cache = driver.lab / ".winter" / "lab" / "cache" / f"{driver.cfg['bench']['repo']}.git"
    shown = pdc.git(cache, "show", f"{driver.bench_base(arm)}:CLAUDE.md")
    return len(shown.stdout) if shown.returncode == 0 else 0


def step(name: str, args: dict) -> list[tuple[str, str]]:
    """What one tool call did, as a reader says it: the files it opened, the words it searched for, or the command."""
    if name == "Read":
        return [("opened", args.get("file_path", ""))]
    if name in ("Grep", "Glob"):
        return [("searched for", args.get("pattern", ""))]
    if name != "Bash":
        return [("used", name)]
    said = []
    for part in re.split(r"\s*(?:&&|\|\||;|\n)\s*", args.get("command", "")):
        words = part.split("|")[0].strip()
        verb = words.split(" ")[0]
        if verb in ("cat", "sed", "head", "tail", "less"):
            files = [w for w in words.split()[1:] if "/" in w or re.search(r"\.\w+$", w)]
            said += [("opened", f) for f in files if not f.startswith(("2>", "/dev/"))]
        elif verb in ("grep", "rg", "egrep", "ugrep"):
            quoted = re.search(r"""(["'])(.+?)\1""", part)
            said.append(("searched for", quoted[2] if quoted else words))
        elif verb in ("find", "ls", "tree"):
            said.append(("listed files", ""))
        elif verb and verb not in ("cd", "echo", "true", "pwd"):
            said.append(("ran", words[:80]))
    return said


def example(data: dict, spec: dict, exp: Path) -> dict | None:
    """One question followed through every arm by one agent: each arm's first try, so nobody picks a flattering one.
    `[report] example = "<id>"` and `example_agent = "<name>"` choose them; else the first that needs its doc."""
    needs = [q["id"] for q in data["questions"] if q["class"] == "doc-only"] or [q["id"] for q in data["questions"]]
    if not needs:
        return None
    qid = spec.get("example", needs[0])
    docs = next(q["docs"] for q in data["questions"] if q["id"] == qid)
    agent = spec.get("example_agent", data["agents"][0]["name"] if data["agents"] else None)
    arms = []
    for a in data["arms"]:
        found = []
        for path in (exp / "results").glob(f"**/{qid}/*.json"):
            r = json.loads(path.read_text())
            if r["arm"] == a["name"] and r.get("agent") == agent and is_valid(r, PDC, None):
                found.append((r["replicate"], path, r))
        if not found:
            continue
        _, path, r = min(found, key=lambda f: f[0])
        steps = []
        for line in path.with_name(f"{path.stem}.transcript.jsonl").read_text().splitlines():
            message = json.loads(line).get("message")
            blocks = message.get("content") if isinstance(message, dict) else None
            for b in blocks if isinstance(blocks, list) else []:
                if b.get("type") == "tool_use":
                    steps += step(b["name"], b["input"])
        kept, deleted = [], r["pdc"]["target"] is None
        for verb, what in steps:
            entry = [verb, re.sub(rf"^.*?/{re.escape(data['bench'])}/|^\./", "", what) if verb == "opened" else what]
            if deleted and verb == "opened" and entry[1] in docs:
                entry[0] = "tried to open the deleted"
            if entry not in kept:
                kept.append(entry)
        arms.append({"arm": a["name"], "replicate": r["replicate"], "steps": kept, "target": r["pdc"]["target"],
                     "outcome": r["pdc"]["outcome"], "turns": r["num_turns"], "cost": r["cost_usd"],
                     "seconds": r["duration_s"], "reply": r["result"]})  # fmt: skip
    return {"question": qid, "agent": agent, "arms": arms}


# ---------------------------------------------------------------------------
# Figures: HTML and CSS only, so they print, scale, and stay selectable. Styles live in report-template.html.
# ---------------------------------------------------------------------------


def arm_cell(a: dict) -> str:
    said = "no docs" if a["role"] == "dark" else a["role"]
    role = f" <small>{esc(said)}</small>" if said != a["label"] else ""
    return f'<th scope="row">{esc(a["label"])}{role}</th>'


def table(head: list[str], rows: list[str], cls: str = "") -> str:
    ths = "".join(f'<th scope="col">{h}</th>' for h in head)
    body = f"<thead><tr>{ths}</tr></thead><tbody>{''.join(rows)}</tbody>"
    return f'<div class="scroll"><table class="{cls}">{body}</table></div>'


def fig_arms(d: dict) -> str:
    planned = f" of {d['planned']}" if partial(d) else ""
    rows = [
        f"<tr>{arm_cell(a)}<td>{esc(a['note'])}</td><td>{esc(', '.join(a['models']) or '—')}</td>"
        f'<td class="n">{a["trials"]}{planned}</td>'
        f'<td class="n">{a["valid"]}</td></tr>'
        for a in d["arms"]
    ]
    return table(["Arm", "What differs", "Model", "Trials", "Valid"], rows)


def fig_headline(d: dict) -> str:
    tiles = "".join(
        f'<div class="tile"><b>{pct(h["n"], h["of"])}</b><span>{esc(a["label"])}</span>'
        f"<small>{h['n']} of {h['of']} {esc(h['label'])}</small></div>"
        for a in d["arms"]
        for h in [a["headline"]]
    )
    return f'<div class="tiles">{tiles}</div>'


def stacked(arms: list[dict], counts) -> str:
    legend = "".join(f'<li><i class="{o}"></i><b>{name}</b> {esc(why)}</li>' for o, (_, name, why) in OUTCOMES.items())
    rows = []
    for a in arms:
        got = counts(a)
        total, right = sum(got.values()), sum(got[o] for o in RIGHT)
        bar = "".join(
            f'<span class="{o}" style="flex:{n}" title="{esc(a["label"])}: {OUTCOMES[o][1]}, {n} of {total}">{n}</span>'
            for o, n in got.items()
            if n
        )
        rows.append(
            f'<tr>{arm_cell(a)}<td class="plot"><div class="stack">{bar}</div></td>'
            f'<td class="n"><b>{pct(right, total)}</b> {right}/{total}</td></tr>'
        )
    return f'<ul class="legend">{legend}</ul>' + table(["Arm", "Trials", "Right"], rows, "bars")


def tally(got: dict) -> str:
    """One cell's outcomes as a small bar of counts."""
    total = sum(got.values())
    parts = "".join(
        f'<span class="{o}" style="flex:{got[o]}" title="{name}, {got[o]} of {total}">{got[o]}</span>'
        for o, (_, name, _) in OUTCOMES.items()
        if got.get(o)
    )
    return f'<div class="stack">{parts}</div>' if parts else "—"


def fig_outcomes(d: dict) -> str:
    if d["kind"] == PDC:
        rows = [
            f'<tr><th scope="row">{esc(g["name"])}</th>'
            + "".join(f"<td>{tally(a['agents'][g['name']]['outcomes'])}</td>" for a in d["arms"])
            + "</tr>"
            for g in d["agents"]
        ]
        split = table(["By agent", *(esc(a["label"]) for a in d["arms"])], rows, "tally") if rows else ""
        return stacked(d["arms"], lambda a: a["outcomes"]) + split
    rows = [
        f'<tr>{arm_cell(a)}<td class="plot"><div class="track"><span class="fill" '
        f'style="width:{100 * h["n"] / h["of"] if h["of"] else 0:.1f}%"></span></div></td>'
        f'<td class="n"><b>{pct(h["n"], h["of"])}</b> {h["n"]}/{h["of"]}</td></tr>'
        for a in d["arms"]
        for h in [a["headline"]]
    ]
    judged = esc(d["arms"][0]["headline"]["label"].capitalize())
    return table(["Arm", "Share of trials, 0 to 100%", judged], rows, "bars")


NO_DARK = '<p class="note">No arm ran without the docs, so nothing shows which questions need one.</p>'


def fig_outcomes_doc_only(d: dict) -> str:
    if not any(q["class"] for q in d["questions"]):
        return NO_DARK
    n = sum(q["class"] == "doc-only" for q in d["questions"])
    return (
        stacked(d["arms"], lambda a: a["classes"]["doc-only"]["outcomes"])
        + f'<p class="note">{n} of {len(d["questions"])} questions: the ones agents mostly got wrong with the docs '
        "deleted.</p>"
    )


def fig_classes(d: dict) -> str:
    """Per class, what each arm got right and what a correct answer cost it."""
    if not any(q["class"] for q in d["questions"]):
        return NO_DARK
    rows = []
    for name in ("doc-only", "derivable"):
        count = sum(q["class"] == name for q in d["questions"])
        rows.append(f'<tr class="group"><th colspan="5" scope="rowgroup">{CLASSES[name]} · {count}</th></tr>')
        for a in d["arms"]:
            c = a["classes"][name]
            cost, turns = c["cost_per_correct"], c["turns"]
            rows.append(
                f'<tr>{arm_cell(a)}<td class="n">{c["correct"]}/{c["trials"]}</td>'
                f'<td class="n">{c["outcomes"]["found"]}/{c["trials"]}</td>'
                f'<td class="n">{"—" if turns is None else f"{turns:.1f}"}</td>'
                f'<td class="n">{"—" if cost is None else dollars(cost)}</td></tr>'
            )
    return table(["Arm", "Right", "Found it", "Mean turns", "Cost per right answer"], rows)


WAYS = {
    "read": ("w1", "opened the target doc"),
    "grep": ("w2", "a search printed the passage"),
    "in context": ("w3", "in a CLAUDE.md the harness loaded"),
    "other tool": ("w4", "another command printed it"),
    "elsewhere": ("w5", "worked out without seeing the doc"),
}


ONE_AGENT = '<p class="note">One agent ran every trial.</p>'


def fig_reached(d: dict, by_agent: bool = False) -> str:
    """Each arm's right answers, split by how the agent reached them, over every agent or one at a time."""

    def row(head: str, got: dict, trials: int) -> str:
        total = sum(got.values())
        bar = "".join(
            f'<span class="{WAYS[w][0]}" style="flex:{got[w]}" title="{w}: {got[w]} of {total}">{got[w]}</span>'
            for w in WAYS
            if got.get(w)
        )
        return (
            f'<tr>{head}<td class="plot"><div class="stack">{bar}</div></td>'
            f'<td class="n"><b>{pct(total, trials)}</b> {total}/{trials}</td></tr>'
        )

    legend = "".join(f'<li><i class="{c}"></i><b>{w}</b> {esc(why)}</li>' for w, (c, why) in WAYS.items())
    if by_agent and not d["agents"]:
        return ONE_AGENT
    rows = [] if by_agent else [row(arm_cell(a), a["reached"], a["valid"]) for a in d["arms"]]
    for g in d["agents"] if by_agent else []:
        rows.append(f'<tr class="group"><th colspan="3" scope="rowgroup">{esc(g["name"])}</th></tr>')
        rows += [
            row(arm_cell(a), a["agents"][g["name"]]["reached"], a["agents"][g["name"]]["trials"]) for a in d["arms"]
        ]
    return f'<ul class="legend">{legend}</ul>' + table(["Arm", "Right answers, by route", "Right"], rows, "bars")


def fig_agents(d: dict) -> str:
    if not d["agents"]:
        return ONE_AGENT
    rows = []
    for g in d["agents"]:
        title = f"{g['name']} · {g['model']}, {g['effort']} effort"
        rows.append(f'<tr class="group"><th colspan="5" scope="rowgroup">{esc(title)}</th></tr>')
        for a in d["arms"]:
            c = a["agents"][g["name"]]
            rows.append(
                f'<tr>{arm_cell(a)}<td class="n">{c["correct"]}/{c["trials"]}</td>'
                f'<td class="n">{c["found"]}/{c["trials"]}</td>'
                f'<td class="n">{"—" if c["turns"] is None else format(c["turns"], ".1f")}</td>'
                f'<td class="n">{"—" if c["cost_per_correct"] is None else dollars(c["cost_per_correct"])}</td></tr>'
            )
    return table(["Arm", "Right", "Found it", "Mean turns", "Cost per right answer"], rows)


def fig_tradeoff(d: dict) -> str:
    """What a session loads up front, beside what answering one question then costs."""
    top = max(a["root_chars"] for a in d["arms"]) or 1
    names = [g["name"] for g in d["agents"]]
    rows = []
    for a in d["arms"]:
        costs = [a["agents"][n]["cost"] for n in names] if names else [mean(a["cost"])]
        turns = mean(a["steps"])
        size = f"{a['root_chars']:,}" if a["root_chars"] else "none"
        rows.append(
            f'<tr>{arm_cell(a)}<td><div class="track"><span class="fill" '
            f'style="width:{100 * a["root_chars"] / top:.0f}%"></span></div><small>{size}</small></td>'
            f'<td class="n">{"—" if turns is None else f"{turns:.1f}"}</td>'
            + "".join(f'<td class="n">{"—" if c is None else dollars(c)}</td>' for c in costs)
            + "</tr>"
        )
    head = ["Arm", "Root CLAUDE.md, characters", "Mean turns", *(map(esc, names) if names else ["Cost per try"])]
    note = " The agent columns are the mean cost of one try." if names else ""
    return (
        table(head, rows, "tradeoff")
        + f'<p class="note">Every session loads the root file, whatever it is asked.{note}</p>'
    )


def fig_example(d: dict) -> str:
    ex = d.get("example")
    if not ex:
        return '<p class="note">No question has trials yet.</p>'
    q = next(q for q in d["questions"] if q["id"] == ex["question"])
    labels = {a["name"]: a for a in d["arms"]}
    rows = []
    for t in ex["arms"]:
        steps = "".join(
            f"<li{' class=hit' if verb == 'opened' and what == t['target'] else ''}>{verb} "
            + (f"<code>{esc(what if len(what) <= 90 else what[:88] + '…')}</code>" if what else "")
            + "</li>"
            for verb, what in t["steps"][:STEPS_MAX]
        )
        if more := len(t["steps"]) - STEPS_MAX:
            steps += f"<li>and {more} more</li>" if more > 0 else ""
        mark, name, _ = OUTCOMES[t["outcome"]]
        rows.append(
            f"<tr>{arm_cell(labels[t['arm']])}<td><ol>{steps}</ol></td>"
            f'<td><i class="mark {t["outcome"]}">{mark}</i> <b>{name}</b>'
            f"<small>{t['turns']} turns · {dollars(t['cost'])} · {t['seconds']:.0f} seconds</small></td></tr>"
        )
    who = f"{esc(ex['agent'])}'s" if ex["agent"] else "the"
    return (
        f"<blockquote>{esc(q['prompt'])}</blockquote>"
        f'<p class="key"><b>Right answer:</b> {esc(q["answer"])} <code>{esc(q["id"])}</code></p>'
        + table(["Arm", "What the agent did", "Result"], rows, "example")
        + f'<p class="note">Each arm shows {who} first try. The doc that holds the answer is in bold.</p>'
    )


STEPS_MAX = 8


def fig_comparison(d: dict) -> str:
    spec = d["comparison"]
    if not spec:
        return '<p class="note">The experiment declared no comparison before its trials.</p>'
    if partial(d):
        done, every = sum(a["valid"] for a in d["arms"]), d["planned"] * len(d["arms"])
        rows = [
            f'<tr><th scope="row">{esc(m["label"])}</th><td class="n">{m["pairs"]}</td>'
            f'<td class="n"><b>{pct(m["right"], m["pairs"])}</b> {m["right"]}</td>'
            f'<td class="n"><b>{pct(m["control"], m["pairs"])}</b> {m["control"]}</td>'
            f'<td class="n">{m["only_arm"]}</td><td class="n">{m["only_control"]}</td></tr>'
            for m in d["matched"]
        ]
        control = esc(spec["control"])
        head = ["Arm", "Tries in both", "Right", f"{control} right", "Only arm right", f"Only {control} right"]
        return (
            f'<p class="key">No call until the run is finished: {done:,} of {every:,} trials have run. Until then, '
            f"this compares each arm with {control} on only the tries both have: same question, same agent.</p>"
            + table(head, rows)
            + f'<p class="note">The call, set before the trials: {esc(spec["treatment"])} is not worse than {control} '
            f"when the 95% interval of their difference stays above -{100 * float(spec['margin']):.0f} points.</p>"
        )
    rows = []
    for m in spec["rows"]:
        head = f'<th scope="row">{MEASURES.get(m["measure"], m["measure"])} <small>{esc(m["agent"])}</small></th>'
        if m["diff"] is None:
            rows.append(f'<tr>{head}<td class="n">—</td><td class="n">—</td><td>{m["call"]}</td></tr>')
            continue
        rows.append(
            f'<tr>{head}<td class="n"><b>{100 * m["diff"]:+.1f}</b></td>'
            f'<td class="n">{100 * m["low"]:+.1f} to {100 * m["high"]:+.1f}</td><td><b>{m["call"]}</b></td></tr>'
        )
    return (
        f'<p class="key">{esc(spec["treatment"])} minus {esc(spec["control"])}, in points. Set before the trials: not '
        f"worse when the 95% interval stays above -{100 * float(spec['margin']):.0f}. The first row decides.</p>"
        + table(["Measure", "Difference", "95% interval", "Call"], rows)
    )


def fig_pairs(d: dict) -> str:
    rows = []
    for a in d["arms"]:
        for scope, p in a.get("pairs", {}).items():
            names = [", ".join(f"<code>{esc(q)}</code>" for q in p[k]) or "none" for k in ("won", "lost")]
            which = "all questions" if scope == "all" else "questions that need the doc"
            rows.append(
                f'<tr><th scope="row">{esc(a["label"])} <small>{which}</small></th>'
                f"<td><b>{len(p['won'])}</b> <small>{names[0]}</small></td>"
                f'<td><b>{len(p["lost"])}</b> <small>{names[1]}</small></td><td class="n">{p["same"]}</td></tr>'
            )
    if not rows:
        return '<p class="note">One arm: there is no control to pair against.</p>'
    return table(["Arm", "Right more often than control", "Less often", "Same"], rows, "pairs")


def mix(d: dict, key: str) -> str:
    """Counts of one label set per arm: shade is the share of that arm's trials with the evidence."""
    total = collections.Counter()
    for a in d["arms"]:
        total.update(a[key])
    rows = []
    for label, _ in total.most_common():
        tds = []
        for a in d["arms"]:
            n, of = a[key].get(label, 0), sum(a[key].values())
            share = n / of if of else 0
            tone = f' style="--share:{100 * share * 0.45:.0f}%"' if n and of >= 5 else ""
            tds.append(f'<td class="shade"{tone} title="{esc(a["label"])}: {n} of {of}">{n or "·"}</td>')
        why = f" <small>{esc(GLOSS[label])}</small>" if label in GLOSS else ""
        rows.append(f'<tr><th scope="row">{esc(label)}{why}</th>{"".join(tds)}</tr>')
    rows.append(
        '<tr class="sum"><th scope="row">total</th>'
        + "".join(f'<td class="shade">{sum(a[key].values())}</td>' for a in d["arms"])
        + "</tr>"
    )
    return table([key.capitalize(), *(esc(a["label"]) for a in d["arms"])], rows, "mix")


def fig_cost(d: dict) -> str:
    tops = {k: max((x for a in d["arms"] for x in a[k] if x is not None), default=0) or 1 for k, _, _ in METRICS}
    rows = []
    for a in d["arms"]:
        tds = []
        for k, _, spec in METRICS:
            xs = [x for x in a[k] if x is not None]
            if not xs:
                tds.append("<td>—</td>")
                continue
            m, floor = mean(xs), "≥ " if k == "cost" and a["unpriced"] else ""
            dots = "".join(f'<i style="left:{100 * x / tops[k]:.1f}%"></i>' for x in xs)
            tds.append(
                f"<td><b>{floor}{spec(m)}</b> <small>{spec(min(xs))} to {spec(max(xs))}</small>"
                f'<div class="strip">{dots}<u style="left:{100 * m / tops[k]:.1f}%"></u></div></td>'
            )
        rows.append(f"<tr>{arm_cell(a)}{''.join(tds)}</tr>")
    partial = sorted({m for a in d["arms"] for m in a["unpriced"]})
    note = f" A cost marked ≥ leaves out {esc(', '.join(partial))}, which has no price." if partial else ""
    return (
        table(["Arm", "Cost per trial", "Turns per trial", "Seconds per trial"], rows, "cost")
        + '<p class="note">Mean, then range. Each dot is a trial and the bar is the mean; each column starts at zero.'
        + f"{note}</p>"
    )


def fig_drift(d: dict) -> str:
    control = next(a for a in d["arms"] if a["role"] == "control")
    twin = next((a for a in d["arms"] if a["role"] == "twin"), None)
    others = [a for a in d["arms"] if a["role"] == "treatment"]

    def rate(a: dict) -> float | None:
        h = a["headline"]
        return 100 * h["n"] / h["of"] if h["of"] else None

    measures = [(esc(control["headline"]["label"].capitalize()), rate, "{:.0f}%".format, "{:.0f} pts".format)]
    measures += [(label, lambda a, k=k: mean(a[k]), spec, spec) for k, label, spec in METRICS]
    rows = []
    for label, get, spec, size in measures:

        def diff(x: float, size=size) -> str:
            return ("+" if x > 0 else "−" if x < 0 else "") + size(abs(x))  # noqa: RUF001 -- a true minus sign

        c, t = get(control), get(twin) if twin else None
        drift = None if c is None or t is None else t - c
        tds = [spec(c) if c is not None else "—", diff(drift) if drift is not None else "—"]
        for a in others:
            v = get(a)
            if v is None or c is None:
                tds.append("—")
                continue
            partial = label == "Cost" and (a["unpriced"] or control["unpriced"])
            judged = (
                "partial cost, not comparable"
                if partial
                else "no twin"
                if drift is None
                else "beyond drift"
                if abs(v - c) > abs(drift)
                else "within drift"
            )
            tds.append(f"{diff(v - c)} <small>{judged}</small>")
        rows.append(f'<tr><th scope="row">{label}</th>' + "".join(f'<td class="n">{x}</td>' for x in tds) + "</tr>")
    note = (
        "The twin is the control run again, so its difference is noise. A difference beyond it is worth a decision "
        "only with enough replicates behind both."
        if twin
        else "No A/A twin ran, so no difference here can be told from noise."
    )
    return (
        table(["Measure", "Control", "Twin's drift", *(esc(a["label"]) for a in others)], rows, "drift")
        + f'<p class="note">{note}</p>'
    )


def fig_trials(d: dict) -> str:
    graded = any(r["fixed"] is not None for a in d["arms"] for r in a["records"])
    rows = [
        f'<tr><th scope="row">{esc(a["label"])} {r["replicate"]}</th><td>{"yes" if r["valid"] else "<b>no</b>"}</td>'
        + (f"<td>{'—' if r['fixed'] is None else 'yes' if r['fixed'] else 'no'}</td>" if graded else "")
        + f"<td>{esc(', '.join(r['reached']) or '—')}</td>"
        + "".join(f'<td class="n">{spec(r[k]) if r[k] is not None else "—"}</td>' for k, _, spec in METRICS)
        + "</tr>"
        for a in d["arms"]
        for r in a["records"]
    ]
    head = ["Trial", "Valid", *(["Fixed"] if graded else []), "Reached", *(label for _, label, _ in METRICS)]
    return table(head, rows)


def fig_questions(d: dict) -> str:
    """The appendix: every question as asked, the answer it is graded against, and where that answer is written."""
    entries = []
    for q in d["questions"]:
        scores = []
        for a in d["arms"]:
            tries = q["cells"].get(a["name"], [])
            right = sum(c["outcome"] in RIGHT for c in tries)
            scores.append(f"{esc(a['label'])} <b>{right}/{len(tries)}</b>")
        docs = "<br>".join(f"<code>{esc(p)}</code>" for p in q["docs"])
        needs = (
            f"<dt>Kind</dt><dd>{CLASSES[q['class']].replace('Questions that need', 'Needs')}</dd>" if q["class"] else ""
        )
        needs = needs.replace("Questions answerable", "Answerable").replace("without it", "without the doc")
        entries.append(
            f'<article class="question" id="q-{esc(q["id"])}"><h3>{esc(q["id"])}</h3>'
            f"<blockquote>{esc(q['prompt'])}</blockquote>"
            f"<dl><dt>Right answer</dt><dd>{esc(q['answer'])}</dd><dt>Written in</dt><dd>{docs}</dd>{needs}"
            f"<dt>Got it right</dt><dd>{' · '.join(scores)}</dd></dl></article>"
        )
    return "".join(entries)


def link_questions(page: str, d: dict) -> str:
    """Every question id set as code, in figures and prose alike, linked to its entry in the appendix."""
    prompts = {q["id"]: q["prompt"] for q in d.get("questions", [])}
    if 'id="q-' not in page:
        return page

    def link(m: re.Match) -> str:
        if m[1] not in prompts:
            return m[0]
        return f'<a class="q" href="#q-{m[1]}" title="{esc(prompts[m[1]])}"><code>{m[1]}</code></a>'

    return re.sub(r'(?:<a class="q"[^>]*>)?<code>([a-z0-9-]+)</code>(?:</a>)?', link, page)


def fig_matrix(d: dict) -> str:
    """Every try of every question as one colored box: a line for the question, then a line of boxes, grouped by arm and
    within an arm by agent. A try that has not run keeps its place."""
    compared = [a["name"] for a in d["arms"] if a["role"] != "dark"]
    agents = d["agents"] or [{"name": None, "replicates": d["replicates"] or 1}]

    def wrong(q: dict) -> bool:
        return any(c["outcome"] not in RIGHT for n in compared for c in q["cells"].get(n, []))

    def boxes(q: dict, arm: str) -> str:
        done = {(c["agent"], c["replicate"]): c["outcome"] for c in q["cells"].get(arm, [])}
        groups = []
        for g in agents:
            tries = []
            for n in range(1, g["replicates"] + 1):
                outcome = done.get((g["name"], n), "unrun")
                name = OUTCOMES[outcome][1] if outcome in OUTCOMES else "Not run"
                tries.append(f'<i class="try {outcome}" title="{esc(g["name"] or "try")} {n}: {name}"></i>')
            groups.append(f'<span class="agent">{"".join(tries)}</span>')
        return f'<div class="tries">{"".join(groups)}</div>'

    def block(q: dict) -> str:
        tag = " <small>answerable without the doc</small>" if q["class"] == "derivable" else ""
        cells = "".join(f"<td>{boxes(q, a['name'])}</td>" for a in d["arms"])
        name = f'<th colspan="{len(d["arms"])}" scope="rowgroup"><code>{esc(q["id"])}</code>{tag}</th>'
        return f'<tbody class="q"><tr>{name}</tr><tr>{cells}</tr></tbody>'

    body = []
    for title, qs in (
        ("At least one wrong answer with the docs there", [q for q in d["questions"] if wrong(q)]),
        ("No wrong answer with the docs there", [q for q in d["questions"] if not wrong(q)]),
    ):
        if qs:
            head = f'<th colspan="{len(d["arms"])}" scope="rowgroup">{title} · {len(qs)}</th>'
            body.append(f'<tbody><tr class="group">{head}</tr></tbody>')
            body += [block(q) for q in sorted(qs, key=lambda q: q["class"] == "derivable")]
    key = "".join(f'<li><i class="try {o}"></i>{name}</li>' for o, (_, name, _) in OUTCOMES.items())
    key += '<li><i class="try unrun"></i>Not run</li>' if partial(d) else ""
    order = ", ".join(f"{esc(g['name'])} ({g['replicates']})" for g in d["agents"])
    note = f" In each arm, left to right: {order}." if order else ""
    heads = "".join(f'<th scope="col">{esc(a["label"])}</th>' for a in d["arms"])
    return (
        f'<ul class="legend">{key}</ul><p class="key">One box per try.{note}</p>'
        f'<div class="scroll"><table class="matrix"><thead><tr>{heads}</tr></thead>{"".join(body)}</table></div>'
    )


RENDER = {
    "arms": fig_arms,
    "headline": fig_headline,
    "outcomes": fig_outcomes,
    "outcomes-doc-only": fig_outcomes_doc_only,
    "comparison": fig_comparison,
    "reached": fig_reached,
    "reached-agents": lambda d: fig_reached(d, by_agent=True),
    "agents": fig_agents,
    "tradeoff": fig_tradeoff,
    "example": fig_example,
    "classes": fig_classes,
    "pairs": fig_pairs,
    "method": lambda d: mix(d, "method"),
    "discovery": lambda d: mix(d, "discovery"),
    "cost": fig_cost,
    "drift": fig_drift,
    "trials": fig_trials,
    "matrix": fig_matrix,
    "questions": fig_questions,
}
ALWAYS = ("arms", "headline", "questions", "example")
EXAMPLE = """<section id="example-section">
<h2>One question, start to finish</h2>
<p>[[What this example shows about the arms, in two sentences.]]</p>
<figure id="example">
<!-- figure:example --><!-- /figure:example -->
</figure>
</section>"""
QUESTIONS = """<section id="questions" class="appendix">
<h2>Appendix: the questions</h2>
<p>Each question as the agents were asked it, with nothing added, and the answer it was graded against.</p>
<!-- figure:questions --><!-- /figure:questions -->
</section>"""


def scaffold(d: dict) -> str:
    def figure(name: str, title: str = "") -> str:
        head = f"<h3>{esc(title)}</h3>\n" if title else ""
        return f'<figure id="{name}">\n{head}<!-- figure:{name} --><!-- /figure:{name} -->\n</figure>'

    results = "\n\n".join(
        f'<article class="finding">\n<h3>{esc(title)}</h3>\n'
        "<p>[[The finding: the claim in bold, the numbers behind it, what the trials that show it did.]]</p>\n"
        f"{figure(name)}\n</article>"
        for name, title in MAIN[d["kind"]]
    )
    more = "\n\n".join(figure(name, title) for name, title in APPENDIX[d["kind"]])
    check = d["kind"] == PDC
    page = (HERE / "report-template.html").read_text()
    fields = {
        "experiment": d["experiment"],
        "kind": "Progressive-disclosure check" if check else "A/B comparison",
        "hypothesis": d["hypothesis"],
        "built": d["built"],
    }
    for k, v in fields.items():
        page = page.replace("{{" + k + "}}", esc(v))
    parts = {"results": results, "example": EXAMPLE if check else "", "more": more}
    for k, v in {**parts, "questions": QUESTIONS if check else ""}.items():
        page = page.replace("{{" + k + "}}", v)
    return page


def fill(page: str, d: dict, figures: Path) -> str:
    """Every figure marker filled again: from `figures/<name>.svg` when one was drawn, else from the data."""

    def sub(m: re.Match) -> str:
        name, drawn = m[1], figures / f"{m[1]}.svg"
        if drawn.exists():
            svg = re.sub(r"^\s*(<\?xml.*?\?>|<!DOCTYPE.*?>)\s*", "", drawn.read_text(), flags=re.S)
            body = f'<div class="drawn">{svg}</div>'
        elif name in RENDER and (name in ALWAYS or name in dict(MAIN[d["kind"]] + APPENDIX[d["kind"]])):
            body = RENDER[name](d)
        else:
            sys.exit(f"figure {name!r} has no {drawn} and is not one of this kind's built-in figures")
        return f"<!-- figure:{name} -->{body}<!-- /figure:{name} -->"

    page = re.sub(r"<!-- figure:([\w-]+) -->.*?<!-- /figure:\1 -->", sub, page, flags=re.S)
    return link_questions(page, d)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("experiment", help="its name, from the lab root, or a path to its folder")
    ap.add_argument("--out", type=Path, help="the report folder (default: <experiment>/report)")
    args = ap.parse_args()
    exp = next(
        (p for p in (Path("experiments") / args.experiment, Path(args.experiment)) if (p / "experiment.toml").exists()),
        None,
    )
    if exp is None:
        sys.exit(f"no experiment {args.experiment!r}; run from the lab root")
    out = args.out or exp / "report"
    d = collect(exp.resolve())
    out.mkdir(parents=True, exist_ok=True)
    (out / "data.json").write_text(json.dumps(d, indent=2) + "\n")
    page = out / "report.html"
    text = fill(page.read_text() if page.exists() else scaffold(d), d, out / "figures")
    page.write_text(text)
    print(f"{page}: {text.count('[[')} placeholders left to write")


if __name__ == "__main__":
    main()
