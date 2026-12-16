from fakes import call, record
from modules.comparison.behavior import fanned_out, files_in_patch, reached
from modules.comparison.junit import junit_outcomes
from modules.comparison.markers_judge import is_off_target
from modules.comparison.settings import FanOutRule


def test_a_read_after_a_cd_still_matches_its_path() -> None:
    made = [call("Bash", command="cd docs && cat guide.md")]
    assert reached(made, {"guide": r"docs/guide\.md", "other": "nope"}) == ["guide"]


def test_fanning_out_takes_enough_spawns_or_a_named_lead() -> None:
    rule = FanOutRule(least=3, leads=("lead",))
    assert not fanned_out(["generic", "generic"], rule)
    assert fanned_out(["generic"] * 3, rule) and fanned_out(["lead"], rule)


def test_findings_all_outside_the_seeded_files_are_off_target() -> None:
    changed = files_in_patch("+++ b/src/app.py\n")
    elsewhere = record(end_state={"findings": [{"anchor": "README.md:1"}]})
    on_it = record(end_state={"findings": [{"anchor": "README.md:1"}, {"anchor": "src/app.py:9"}]})
    assert is_off_target(elsewhere, changed) and not is_off_target(on_it, changed)
    assert not is_off_target(record(end_state={"findings": []}), changed)


def test_junit_names_each_test_as_pytest_does() -> None:
    xml = (
        '<s><testcase classname="tests.test_a" name="one"/><testcase classname="tests.test_a.TestB" name="two">'
        '<failure/></testcase><testcase classname="tests.test_a" name="three"><skipped/></testcase></s>'
    )
    assert junit_outcomes(xml) == {
        "tests/test_a.py::one": True,
        "tests/test_a.py::TestB::two": False,
        "tests/test_a.py::three": True,
    }
