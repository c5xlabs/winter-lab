import json
from pathlib import Path

from fakes import record
from modules.experiment.internal.file_trial_repository import FileTrialRepository
from modules.experiment.results_layout import TrialFiles


def test_a_record_comes_back_as_it_was_saved(tmp_path: Path) -> None:
    trials, files = FileTrialRepository(), TrialFiles(tmp_path / "cell", "1")
    trials.save(files, record(extra={"question": "q"}))
    assert trials.find(files) == record(extra={"question": "q"})
    assert json.loads(files.record.read_text())["question"] == "q"


def test_saving_a_types_part_leaves_the_rest_as_written(tmp_path: Path) -> None:
    files = TrialFiles(tmp_path, "1")
    files.record.write_text(json.dumps({"from_an_older_driver": 1, "pdc": {"old": True}, "arm": "a"}))
    FileTrialRepository().save_extra(files, {"pdc": {"new": True}})
    assert (
        files.record.read_text()
        == json.dumps({"from_an_older_driver": 1, "pdc": {"new": True}, "arm": "a"}, indent=2) + "\n"
    )


def test_only_trials_are_read_and_by_number(tmp_path: Path) -> None:
    trials = FileTrialRepository()
    for stem in ("10", "2"):
        trials.save(TrialFiles(tmp_path, stem), record(replicate=int(stem)))
    (tmp_path / "arm-a.json").write_text("{}")
    assert [t.record.replicate for t in trials.in_folder(tmp_path)] == [2, 10]
