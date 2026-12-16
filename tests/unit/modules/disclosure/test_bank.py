import pytest

from core.errors import LabError
from modules.disclosure.bank import bank_from
from modules.disclosure.settings import DisclosureArm

ENTRY = {
    "id": "q",
    "target": ["docs/old.md", "docs/new.md"],
    "prompt": "How many?",
    "evidence": "It is  Four",
    "answer": "4",
}


def test_a_moved_doc_resolves_to_the_path_that_has_the_passage() -> None:
    question = bank_from({"questions": [ENTRY]}, "b").question("q")
    files = {"docs/old.md": "See new.md.", "docs/new.md": "it is\nfour"}
    assert question.resolve_target(files.get) == "docs/new.md"
    assert question.resolve_target({**files, "docs/old.md": "it is four"}.get) is None


def test_a_dark_arm_goes_without_every_target() -> None:
    bank = bank_from({"questions": [ENTRY]}, "b")
    assert bank.removed_from(DisclosureArm(is_dark=True, remove=("CLAUDE.md",))) == (
        "CLAUDE.md",
        *ENTRY["target"][::-1],
    )
    assert bank.removed_from(DisclosureArm()) == ()


@pytest.mark.parametrize(
    ("change", "why"), [({"answer": ""}, "has no `answer`"), ({"id": "Not OK"}, "must be lowercase words")]
)
def test_a_malformed_question_is_refused(change: dict, why: str) -> None:
    with pytest.raises(LabError, match=why):
        bank_from({"questions": [ENTRY | change]}, "b")


def test_a_prompt_may_not_give_the_answer_away() -> None:
    prompt = "I just changed docs/new.md so it is four, right?"
    findings = " ".join(bank_from({"questions": [ENTRY | {"prompt": prompt}]}, "b").question("q").prompt_findings())
    assert "names its target (docs/new.md)" in findings
    assert "quotes its evidence" in findings
    assert "claims work already done" in findings
