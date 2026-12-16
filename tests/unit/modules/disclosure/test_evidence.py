from fakes import call, calls
from modules.disclosure.bank import Question
from modules.disclosure.evidence import read_evidence

Q = Question("q", ("docs/api/limits.md",), "How many?", ("the limit is four",), "Four.")
TARGET = Q.targets[0]
PASSAGE = "# Limits\n\nThe limit is four."


def read(*made, root: str = "", target: str | None = TARGET):
    return read_evidence(calls(*made), Q, target, root, [r"index\.md$"])


def test_a_doc_found_through_an_index() -> None:
    seen = read(
        call("Read", "[limits](api/limits.md)", file_path="/r/docs/index.md"),
        call("Read", PASSAGE, file_path=f"/r/{TARGET}"),
    )
    assert (seen.exposed, seen.method, seen.exposure_call) == (True, "read-tool", 1)
    assert (seen.discovery.source, seen.discovery.is_index) == ("doc", True)
    assert seen.docs_opened == ("/r/docs/index.md",)


def test_a_doc_the_root_names() -> None:
    seen = read(call("Bash", PASSAGE, command=f"cd /r && cat {TARGET}"), root=f"[limits]({TARGET})")
    assert (seen.method, seen.discovery.source) == ("bash-file", "root")


def test_a_search_that_prints_the_passage() -> None:
    seen = read(call("Bash", f"{TARGET}: The limit is four.", command="grep -rn limit ."), root=f"[limits]({TARGET})")
    assert (seen.method, seen.discovery.source, seen.opened_target) == ("bash-grep", "search", False)


def test_opening_the_doc_without_reaching_the_passage() -> None:
    seen = read(call("Read", "# Limits", file_path=f"/r/{TARGET}", limit=1))
    assert not seen.exposed and seen.opened_target


def test_a_passage_in_the_root_file_needs_no_call() -> None:
    seen = read(root="The limit is four")
    assert (seen.exposed, seen.method, seen.calls_before_exposure) == (True, "root-context", 0)


def test_a_packages_own_root_file_is_loaded_by_the_harness() -> None:
    seen = read(call("Bash", "", command="ls packages/api/src"), target="packages/api/CLAUDE.md")
    assert (seen.exposed, seen.method, seen.discovery.source) == (True, "nested-context", "auto")


def test_never_meeting_it() -> None:
    seen = read(call("Read", "x = 4", file_path="/r/app.py"))
    assert (seen.exposed, seen.discovery.source, seen.calls) == (False, "none", 1)
