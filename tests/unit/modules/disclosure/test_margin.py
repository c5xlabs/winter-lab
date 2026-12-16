import pytest

from modules.disclosure.margin import difference

RIGHT, WRONG = [True] * 4, [False] * 4


@pytest.mark.parametrize(
    ("pairs", "call"),
    [
        ([(RIGHT, RIGHT)] * 10, "not worse"),
        ([(RIGHT, WRONG)] * 10, "worse"),
        ([(RIGHT[:2] + WRONG[:2], WRONG[:2] + RIGHT[:2])] * 2, "unresolved"),
        ([([True], [True])], "no data"),
    ],
)
def test_the_interval_decides_the_call(pairs: list, call: str) -> None:
    assert difference(pairs, margin=0.05).call == call


def test_every_question_weighs_the_same() -> None:
    found = difference([(RIGHT, WRONG[:2]), (RIGHT * 5, RIGHT * 5)], margin=0.05)
    assert (found.questions, found.diff) == (2, -0.5)


def test_the_same_trials_give_the_same_interval() -> None:
    pairs = [(RIGHT, WRONG), (RIGHT, RIGHT), (WRONG, RIGHT)]
    assert difference(pairs, 0.05) == difference(pairs, 0.05)
