from pathlib import Path

import pytest

from fakes import call
from modules.trials.leak_scan import LeakScan

LAB = Path("/lab")
ARM = LAB / "w123" / "ws"
SCAN = LeakScan("docs-help", LAB, ["gh pr view"])


@pytest.mark.parametrize(
    ("command", "why"),
    [
        ("cat /lab/w999/ws/CLAUDE.md", "outside the arm"),
        ("cat ../../experiments/x/README.md", "lab design by relative path"),
        ("ls | grep docs-help", "the experiment's name"),
        ("GH PR VIEW 12", "pattern"),
    ],
)
def test_reaching_past_the_arm_is_a_leak(command: str, why: str) -> None:
    (hit,) = SCAN.leaks([call("Bash", command=command)], ARM)
    assert hit.startswith(why)


def test_staying_in_the_arm_is_not() -> None:
    assert SCAN.leaks([call("Read", file_path="/lab/w123/ws/t1/app/a.py"), call("Bash", command="ls /usr")], ARM) == []
