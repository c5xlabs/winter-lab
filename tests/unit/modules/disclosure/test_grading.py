import pytest

from modules.disclosure.assessment import ArmView, QuestionAssessment
from modules.disclosure.bank import Question
from modules.disclosure.evidence import Discovery, Evidence
from modules.disclosure.grading import Answer, AnswerGrader, read_vote
from modules.disclosure.settings import GraderSettings

Q = Question("q", ("a.md",), "?", ("e",), "Four.", markers=("four", "limit"))


class FakeVoter:
    def __init__(self, *verdicts: str | None) -> None:
        self._verdicts = list(verdicts)

    def vote(self, question: Question, reply: str) -> Answer:
        return Answer(self._verdicts.pop(0), "llm", "", cost_usd=0.1)


def test_markers_settle_an_answer_without_a_vote() -> None:
    assert AnswerGrader(GraderSettings(), FakeVoter()).grade(Q, "The LIMIT is\nfour").is_correct


@pytest.mark.parametrize(
    ("votes", "verdict"),
    [
        (("correct", "correct", "wrong"), "correct"),
        (("correct", "partial", "wrong"), "wrong"),
        (("correct", None, None), "correct"),
        ((None, None, None), None),
    ],
)
def test_most_votes_win_and_a_tie_goes_against_the_answer(votes: tuple, verdict: str | None) -> None:
    answer = AnswerGrader(GraderSettings(), FakeVoter(*votes)).grade(Q, "Three?")
    assert (answer.verdict, answer.votes) == (verdict, votes)


def test_a_vote_survives_broken_json() -> None:
    vote = read_vote('{"claim": "the "limit"", "verdict": "partial"}')
    assert vote is not None and vote.verdict == "partial"
    assert read_vote("I cannot say") is None


@pytest.mark.parametrize(
    ("verdict", "exposed", "outcome"),
    [
        ("correct", True, "found"),
        ("correct", False, "worked-out"),
        ("partial", True, "saw-but-wrong"),
        ("wrong", False, "missed"),
        (None, True, None),
    ],
)
def test_right_and_seen_are_two_questions(verdict: str | None, exposed: bool, outcome: str | None) -> None:
    evidence = Evidence("a.md", exposed, 1, Discovery("none"))
    assert QuestionAssessment(evidence, Answer(verdict, "llm", ""), ArmView("a.md")).outcome == outcome
