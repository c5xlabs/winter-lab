"""Whether one arm is no worse than another by more than a margin. Pure."""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from modules.disclosure.assessment import JudgedTrial
from modules.disclosure.settings import ComparisonRule

RESAMPLES = 10_000
NOT_WORSE, WORSE, UNRESOLVED, NO_DATA = "not worse", "worse", "unresolved", "no data"


@dataclass(frozen=True)
class Interval:
    low: float
    high: float


@dataclass(frozen=True)
class Difference:
    """The treatment's rate minus the control's, each question paired with itself. `interval` bounds it at 95% on these
    questions, from the spread of each one's own trials, and the call rests on that. `wide` resamples the questions too:
    what it could be on others like them."""

    questions: int
    call: str
    diff: float = 0.0
    interval: Interval = Interval(0.0, 0.0)
    wide: Interval = Interval(0.0, 0.0)

    @property
    def is_known(self) -> bool:
        return self.questions > 0


@dataclass(frozen=True)
class ComparisonRow:
    """One measure of the declared comparison, over every agent or one."""

    measure: str
    agent: str | None
    difference: Difference


def compare(
    judged: Mapping[str, Mapping[str, list[JudgedTrial]]], agents: Sequence[str], rule: ComparisonRule, asked: int
) -> list[ComparisonRow]:
    """The declared comparison, the row that decides first. Until all `asked` questions have trials in both arms, no row
    makes a call."""
    measures: list[tuple[str, str | None, Callable[[JudgedTrial], bool]]] = [
        ("correct", None, lambda t: t.is_correct),
        ("found", None, lambda t: t.is_found),
        *(("correct", agent, lambda t: t.is_correct) for agent in agents),
    ]
    rows = []
    for measure, agent, hit in measures:
        found = difference(_paired(judged[rule.control], judged[rule.treatment], agent, hit), rule.margin)
        if found.questions < asked:
            found = replace(found, call=f"not finished: {found.questions} of {asked} questions")
        rows.append(ComparisonRow(measure, agent, found))
    return rows


def difference(pairs: Sequence[tuple[Sequence[bool], Sequence[bool]]], margin: float) -> Difference:
    """The difference over questions, each given as its control's and its treatment's hits. One needs two trials in each
    arm to say how its own trials spread."""
    diffs, variance = [], 0.0
    for control, treatment in pairs:
        if min(len(control), len(treatment)) < 2:
            continue
        a, b = sum(control) / len(control), sum(treatment) / len(treatment)
        diffs.append(b - a)
        variance += a * (1 - a) / (len(control) - 1) + b * (1 - b) / (len(treatment) - 1)
    if not diffs:
        return Difference(0, NO_DATA)
    diff, half = sum(diffs) / len(diffs), 1.96 * variance**0.5 / len(diffs)
    interval = Interval(diff - half, diff + half)
    call = NOT_WORSE if interval.low > -margin else WORSE if interval.high < -margin else UNRESOLVED
    return Difference(len(diffs), call, diff, interval, _over_other_questions(diffs))


def _over_other_questions(diffs: Sequence[float]) -> Interval:
    rng = random.Random(0)  # seeded, so a verdict written twice says the same
    means = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(RESAMPLES))
    return Interval(means[249], means[9749])


def _paired(
    control: Mapping[str, list[JudgedTrial]],
    treatment: Mapping[str, list[JudgedTrial]],
    agent: str | None,
    hit: Callable[[JudgedTrial], bool],
) -> list[tuple[list[bool], list[bool]]]:
    def hits(trials: list[JudgedTrial]) -> list[bool]:
        return [hit(t) for t in trials if agent is None or t.agent == agent]

    return [(hits(trials), hits(treatment.get(qid, []))) for qid, trials in control.items()]
