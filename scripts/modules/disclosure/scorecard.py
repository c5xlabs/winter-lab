"""The scorecard: a disclosure check's results as markdown. Pure."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from core.markdown_table import markdown_table
from core.values import mean, shown
from modules.disclosure.assessment import (
    ELSEWHERE,
    FOUND,
    MISSED,
    ROUTES,
    SAW_BUT_WRONG,
    WORKED_OUT,
    Judged,
    JudgedTrial,
    is_derivable,
)
from modules.disclosure.margin import ComparisonRow, Interval
from modules.disclosure.settings import ComparisonRule
from modules.experiment.model import Arm

LETTERS = {FOUND: "F", WORKED_OUT: "W", SAW_BUT_WRONG: "S", MISSED: "M", None: "?"}


@dataclass(frozen=True)
class Scorecard:
    """Everything the scorecard is written from. `left_out` counts each arm's invalid trials."""

    experiment: str
    hypothesis: str
    arms: Sequence[Arm]
    agents: Sequence[str]
    questions: Sequence[str]
    judged: Judged
    dark_arm: str | None = None
    rule: ComparisonRule | None = None
    comparison: Sequence[ComparisonRow] = ()
    left_out: Mapping[str, int] = field(default_factory=dict)

    def trials(self, arm: str, agent: str | None = None) -> list[JudgedTrial]:
        return [t for ts in self.judged[arm].values() for t in ts if agent is None or t.agent == agent]


def render(card: Scorecard) -> str:
    lines = [f"# Scorecard — `{card.experiment}`", "", f"Hypothesis: {card.hypothesis}", ""]
    lines += [*_by_arm(card), *_comparison(card), *_how_answered(card), *_by_agent(card), *_by_class(card)]
    lines += _by_question(card)
    if card.left_out:
        counted = ", ".join(f"`{arm}` {n}" for arm, n in card.left_out.items())
        lines += ["", f"Invalid trials (errored, tampered, leaked, or empty), left out: {counted}"]
    return "\n".join(lines) + "\n"


def _by_arm(card: Scorecard) -> list[str]:
    head = [
        "Arm",
        "What differs",
        "Trials",
        "Found",
        "Correct",
        "Exposed",
        "Worked out",
        "Saw but wrong",
        "Exposed by",
        "Path learned from",
        "Mean turns",
        "Mean cost $",
        "Cost per correct $",
    ]
    rows = []
    for arm in card.arms:
        trials = card.trials(arm.name)
        seen = [t.assessment for t in trials]
        rows.append(
            [
                f"`{arm.name}`",
                arm.note,
                len(trials),
                _share(t.is_found for t in trials),
                _share(t.is_correct for t in trials),
                _share(a.evidence.exposed for a in seen),
                sum(a.outcome == WORKED_OUT for a in seen),
                sum(a.outcome == SAW_BUT_WRONG for a in seen),
                _counted(a.evidence.method for a in seen if a.evidence.exposed),
                _counted(a.evidence.discovery.source for a in seen if a.met_target),
                _turns(trials),
                _cost(trials),
                _cost_per_correct(trials),
            ]
        )
    note = (
        "Found: correct, and an evidence passage from the target reached the trial. Worked out: correct without it, "
        "from the code or other docs. Saw but wrong: the passage reached it and the answer is still not correct. Cost "
        "per correct: the arm's whole cost over its correct answers, so a cheap wrong answer does not look like a "
        "saving."
    )
    return ["## By arm", "", *markdown_table(head, rows), "", note, ""]


def _comparison(card: Scorecard) -> list[str]:
    if (rule := card.rule) is None:
        return []
    rows = []
    for row in card.comparison:
        d, agent = row.difference, row.agent or "all"
        if not d.is_known:
            rows.append([row.measure, agent, 0, "—", "—", d.call, "—"])
            continue
        points = f"{100 * d.diff:+.1f}"
        rows.append([row.measure, agent, d.questions, points, _points(d.interval), d.call, _points(d.wide)])
    head = [
        "Measure",
        "Agent",
        "Questions",
        "Difference, points",
        "95% interval",
        "Call",
        "Interval over other questions",
    ]
    note = (
        f"Not worse means the 95% interval stays above -{100 * rule.margin:.0f} points. The first row decides; the "
        "rest are for reading, and one agent alone has fewer trials and a wider interval. The last column takes the "
        "questions as a sample of others like them, so it is wider."
    )
    return [f"## `{rule.treatment}` against `{rule.control}`", "", note, "", *markdown_table(head, rows), ""]


def _how_answered(card: Scorecard) -> list[str]:
    """Every correct answer, by how the agent reached it: per arm, then per agent within each arm."""
    routes = [*ROUTES, ELSEWHERE]
    rows = []
    for arm in card.arms:
        for agent in (None, *card.agents):
            trials = card.trials(arm.name, agent)
            right = [t for t in trials if t.is_correct]
            by = Counter(t.assessment.route for t in right)
            shares = [_part(by[route], len(right)) for route in routes]
            rows.append([f"`{arm.name}`", agent or "all", len(trials), _part(len(right), len(trials)), *shares])
    head = ["Arm", "Agent", "Trials", "Correct", *(route.capitalize() for route in routes)]
    note = (
        "Read: the target opened with Read or a Bash file read. Grep: a search printed the passage. In context: the "
        "passage was in a `CLAUDE.md` the harness loaded. Elsewhere: correct with no sight of the target's passage."
    )
    return ["## How correct answers were reached", "", note, "", *markdown_table(head, rows), ""]


def _by_agent(card: Scorecard) -> list[str]:
    if not card.agents:
        return []
    head = ["Agent", "Arm", "Trials", "Correct", "Found", "Mean turns", "Mean cost $", "Cost per correct $"]
    rows = []
    for agent in card.agents:
        for arm in card.arms:
            trials = card.trials(arm.name, agent)
            rows.append(
                [
                    agent,
                    f"`{arm.name}`",
                    len(trials),
                    _share(t.is_correct for t in trials),
                    _share(t.is_found for t in trials),
                    _turns(trials),
                    _cost(trials),
                    _cost_per_correct(trials),
                ]
            )
    return ["## By agent", "", *markdown_table(head, rows), ""]


def _by_class(card: Scorecard) -> list[str]:
    """Each arm's results over the questions that need their doc and over those that do not."""
    if card.dark_arm is None:
        return []
    classes: dict[str, list[str]] = {"derivable": [], "doc-only": []}
    for question in card.questions:
        if trials := card.judged[card.dark_arm].get(question):
            classes["derivable" if is_derivable(trials) else "doc-only"].append(question)
    rows = []
    for name, questions in classes.items():
        for arm in card.arms:
            trials = [t for q in questions for t in card.judged[arm.name].get(q, [])]
            rows.append(
                [
                    f"{name} ({len(questions)})",
                    f"`{arm.name}`",
                    len(trials),
                    _share(t.is_correct for t in trials),
                    _share(t.is_found for t in trials),
                    _turns(trials),
                    _cost_per_correct(trials),
                ]
            )
    note = (
        f"Split by the dark arm, `{card.dark_arm}`, which had no target docs: a question it mostly answered is "
        "derivable from the code or other docs; the rest need their doc."
    )
    head = ["Class", "Arm", "Trials", "Correct", "Found", "Mean turns", "Cost per correct $"]
    derivable = ", ".join(f"`{q}`" for q in classes["derivable"]) or "none"
    table = markdown_table(head, rows)
    return ["## Derivable and doc-only questions", "", note, "", *table, "", f"Derivable: {derivable}.", ""]


def _by_question(card: Scorecard) -> list[str]:
    note = (
        "Each cell is the outcome of every replicate: F found, W worked out, S saw but wrong, M missed; then how the "
        "evidence arrived and where the target's path came from."
    )
    head = ["Question", *(f"`{arm.name}`" for arm in card.arms)]
    rows = [[f"`{q}`", *(_cell(card.judged[arm.name].get(q, [])) for arm in card.arms)] for q in card.questions]
    return ["## By question", "", note, "", *markdown_table(head, rows)]


def _cell(trials: list[JudgedTrial]) -> str:
    if not trials:
        return "—"
    seen = [t.assessment for t in trials]
    outcomes = "".join(LETTERS[a.outcome] for a in seen)
    methods = _counted(a.evidence.method for a in seen if a.evidence.exposed)
    return f"{outcomes}<br>{methods}<br>{_counted(a.discovery_label for a in seen if a.met_target)}"


def _part(n: int, of: int) -> str:
    return f"{n}/{of} ({100 * n // of}%)" if of else "—"


def _share(hits: Iterable[bool]) -> str:
    counted = list(hits)
    return _part(sum(counted), len(counted))


def _counted(values: Iterable[str | None]) -> str:
    return " · ".join(f"{value} {n}" for value, n in Counter(values).most_common()) or "—"


def _points(interval: Interval) -> str:
    return f"{100 * interval.low:+.1f} to {100 * interval.high:+.1f}"


def _turns(trials: list[JudgedTrial]) -> str:
    return shown(mean(t.turns for t in trials), ".1f")


def _cost(trials: list[JudgedTrial]) -> str:
    return shown(mean(t.cost_usd for t in trials), ".4f")


def _cost_per_correct(trials: list[JudgedTrial]) -> str:
    correct = sum(t.is_correct for t in trials)
    return f"{sum(t.cost_usd or 0 for t in trials) / correct:.4f}" if correct else "—"
