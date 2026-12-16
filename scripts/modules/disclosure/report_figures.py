"""The figures of a disclosure check's report."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence

from core.values import mean
from modules.disclosure.assessment import FOUND, MISSED, SAW_BUT_WRONG, WORKED_OUT
from modules.report.content import Data
from modules.report.figures import is_partial
from modules.report.html import arm_cell, dollars, esc, note, pct, table

# The records' outcome keys, best first, and what a reader sees: a mark, a name, and what it means. A partly right
# answer counts as wrong.
OUTCOMES = {
    FOUND: ("✓", "Found it", "right, and it saw the doc"),
    WORKED_OUT: ("✓", "Worked it out", "right, without seeing the doc"),
    SAW_BUT_WRONG: ("✗", "Saw it, still wrong", "saw the doc, and the answer is wrong"),
    MISSED: ("✗", "Missed it", "wrong, and never saw the doc"),
}
RIGHT = (FOUND, WORKED_OUT)
CLASSES = {"doc-only": "Questions that need the doc", "derivable": "Questions answerable without it"}
MEASURES = {"correct": "Right", "found": OUTCOMES[FOUND][1]}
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
WAYS = {
    "read": ("w1", "opened the target doc"),
    "grep": ("w2", "a search printed the passage"),
    "in context": ("w3", "in a CLAUDE.md the harness loaded"),
    "other tool": ("w4", "another command printed it"),
    "elsewhere": ("w5", "worked out without seeing the doc"),
}
NO_DARK = note("No arm ran without the docs, so nothing shows which questions need one.")
ONE_AGENT = note("One agent ran every trial.")
STEPS_MAX = 8


def stacked(arms: Sequence[Data], counts: Callable[[Data], dict[str, int]]) -> str:
    """Each arm's outcomes as one bar of counts."""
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


def fig_outcomes(d: Data) -> str:
    rows = [
        f'<tr><th scope="row">{esc(g["name"])}</th>'
        + "".join(f"<td>{tally(a['agents'][g['name']]['outcomes'])}</td>" for a in d["arms"])
        + "</tr>"
        for g in d["agents"]
    ]
    split = table(["By agent", *(esc(a["label"]) for a in d["arms"])], rows, "tally") if rows else ""
    return stacked(d["arms"], lambda a: a["outcomes"]) + split


def fig_outcomes_doc_only(d: Data) -> str:
    if not any(q["class"] for q in d["questions"]):
        return NO_DARK
    n = sum(q["class"] == "doc-only" for q in d["questions"])
    return stacked(d["arms"], lambda a: a["classes"]["doc-only"]["outcomes"]) + note(
        f"{n} of {len(d['questions'])} questions: the ones agents mostly got wrong with the docs deleted."
    )


def fig_classes(d: Data) -> str:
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


def fig_reached(d: Data, by_agent: bool = False) -> str:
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


def fig_agents(d: Data) -> str:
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


def fig_tradeoff(d: Data) -> str:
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
    agents = " The agent columns are the mean cost of one try." if names else ""
    said = f"Every session loads the root file, whatever it is asked.{agents}"
    return table(head, rows, "tradeoff") + note(said)


def fig_example(d: Data) -> str:
    ex = d.get("example")
    if not ex:
        return note("No question has trials yet.")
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
        + note(f"Each arm shows {who} first try. The doc that holds the answer is in bold.")
    )


def fig_comparison(d: Data) -> str:
    spec = d["comparison"]
    if not spec:
        return note("The experiment declared no comparison before its trials.")
    if is_partial(d):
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
            + note(
                f"The call, set before the trials: {esc(spec['treatment'])} is not worse than {control} when the 95% "
                f"interval of their difference stays above -{100 * float(spec['margin']):.0f} points."
            )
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


def fig_pairs(d: Data) -> str:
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
        return note("One arm: there is no control to pair against.")
    return table(["Arm", "Right more often than control", "Less often", "Same"], rows, "pairs")


def mix(d: Data, key: str) -> str:
    """Counts of one label set per arm: shade is the share of that arm's trials with the evidence."""
    total = Counter()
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


def fig_questions(d: Data) -> str:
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


def link_questions(page: str, d: Data) -> str:
    """Every question id set as code, in figures and prose alike, linked to its entry in the appendix."""
    prompts = {q["id"]: q["prompt"] for q in d.get("questions", [])}
    if 'id="q-' not in page:
        return page

    def link(m: re.Match) -> str:
        if m[1] not in prompts:
            return m[0]
        return f'<a class="q" href="#q-{m[1]}" title="{esc(prompts[m[1]])}"><code>{m[1]}</code></a>'

    return re.sub(r'(?:<a class="q"[^>]*>)?<code>([a-z0-9-]+)</code>(?:</a>)?', link, page)


def fig_matrix(d: Data) -> str:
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
    key += '<li><i class="try unrun"></i>Not run</li>' if is_partial(d) else ""
    order = ", ".join(f"{esc(g['name'])} ({g['replicates']})" for g in d["agents"])
    said = f" In each arm, left to right: {order}." if order else ""
    heads = "".join(f'<th scope="col">{esc(a["label"])}</th>' for a in d["arms"])
    return (
        f'<ul class="legend">{key}</ul><p class="key">One box per try.{said}</p>'
        f'<div class="scroll"><table class="matrix"><thead><tr>{heads}</tr></thead>{"".join(body)}</table></div>'
    )
