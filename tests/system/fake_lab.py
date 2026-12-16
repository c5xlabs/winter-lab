"""Builds a miniature lab on disk — a workspace, its extension, and one project repo, all with real git history — and
runs the driver in it with stand-ins for `winter`, `claude`, and `opencode` first on the PATH."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

BIN = Path(__file__).resolve().parent / "bin"
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
ARMS = {
    "ab": ["plain", "twin", "told", "peek"],
    "fix": ["only"],
    "oc": ["claude", "open"],
    "qs": ["before", "after", "no-root", "dark"],
}

AB = """
hypothesis = "A told reviewer finds the bug."
workspace = "ws"
base = "{ws}"
factors = ["entry"]
harness = "claude"
model = "claude-opus-5-5"
effort = "low"
replicates = 2
prompt_cache_ttl = "1h"
disallowed_tools = ["WebSearch"]
subagents_follow_arm = true

[bench]
scenario = "divide"
prompt = "prompts/plain.md"
allowed_tools = ["Read"]

[judge]
kind = "markers"
markers = ["divides by zero"]

[judge.reached]
guide = 'docs/guide\\.md'

[judge.fan_out]
min = 3
leads = ["reviewer"]

[[repo]]
name = "ext"
variants = {{ loud = "loud.patch" }}

[[arm]]
name = "plain"
entry = "plain"
note = "control"

[[arm]]
name = "twin"
entry = "twin"
note = "A/A twin"

[[arm]]
name = "told"
entry = "told"
prompt = "prompts/told.md"
patch = "told.patch"
repos = {{ ext = "loud" }}

[[arm]]
name = "peek"
entry = "peek"
prompt = "prompts/peek.md"
model = "claude-haiku-5-5"
"""

FIX = """
hypothesis = "The bug gets fixed."
workspace = "ws"
base = "{ws}"
factors = ["entry"]
model = "claude-opus-5-5"
replicates = 1
budget_usd_per_trial = 5

[bench]
repo = "app"
seed_base = "{app}"
prompt = "fix.md"
setup = ["echo ready > .ready"]
cwd = "{{{{trial_dir}}}}/app"

[judge]
kind = "tests"
run = ["{python}", "judge.py", "{{junit}}"]
targets = ["tests/test_app.py::test_zero"]

[[arm]]
name = "only"
entry = "only"
"""

OC = """
hypothesis = "Either harness does."
workspace = "ws"
base = "{ws}"
factors = ["harness", "model"]
model = "claude-opus-5-5"
replicates = 1
account_connectors = true
opencode_config = {{ share = "disabled" }}

[prices."openai/gpt"]
input = 1.0
cache_read = 0.1
cache_write = 1.25
output = 10.0

[subagents.opencode]
model = "openai/mini"

[bench]
repo = "app"
seed_base = "{app}"
prompt = "plain.md"

[[arm]]
name = "claude"
harness = "claude"

[[arm]]
name = "open"
harness = "opencode"
model = "openai/gpt"
effort = "high"
"""

QS = """
kind = "progressive-disclosure-check"
hypothesis = "An index is enough."
workspace = "ws"
base = "{ws}"
factors = ["treatment", "model"]
model = "claude-haiku-5-5"
bank = "bank"
parallel = 2

[comparison]
control = "before"
treatment = "after"
margin = 0.1

[grader]
votes = 1

[[agent]]
name = "haiku"
model = "claude-haiku-5-5"
effort = "low"
replicates = 2

[[agent]]
name = "sonnet"
model = "claude-sonnet-5-5"
replicates = 1

[bench]
repo = "app"
seed_base = "{app}"
cwd = "{{{{trial_dir}}}}/app"

[[repo]]
name = "app"
author = "Dev <dev@localhost>"
variants = {{ before = "before.patch", after = "after.patch" }}

[[arm]]
name = "before"
treatment = "before"
repos = {{ app = "before" }}
note = "direct links"

[[arm]]
name = "after"
treatment = "after"
repos = {{ app = "after" }}

[[arm]]
name = "no-root"
treatment = "no-root"
repos = {{ app = "before" }}
remove = ["CLAUDE.md"]

[[arm]]
name = "dark"
treatment = "dark"
repos = {{ app = "before" }}
dark = true

[report]
example = "widget-count"
example_agent = "sonnet"
"""

BANK = """
indexes: ['CLAUDE\\.md$', 'index\\.md$']
questions:
  - id: widget-count
    target: docs/crates.md
    prompt: Asking for a friend, how many widgets fit in one crate?
    evidence: a crate holds forty-two widgets
    answer: Forty-two.
    accept: [It is forty-two.]
    reject: [Seven.]
  - id: paint-color
    target: [docs/color.md, docs/paint.md]
    prompt: which color is the door painted?
    evidence: the door is teal
    answer: Teal.
    markers: [teal]
"""

JUDGE = """
import sys
sys.path.insert(0, ".")
from app import ratio
def case(name, ok):
    return f'<testcase classname="tests.test_app" name="{name}">' + ("" if ok else "<failure/>") + "</testcase>"
def zero():
    try:
        return ratio(1, 0) == 0
    except ZeroDivisionError:
        return False
open(sys.argv[1], "w").write("<testsuite>" + case("test_zero", zero())
  + case("test_half", ratio(1, 2) == .5) + "</testsuite>")
"""


@dataclass
class Ran:
    code: int
    out: str
    err: str


@dataclass
class FakeLab:
    """One miniature lab and the way to run the driver in it."""

    home: Path
    scripts: Path = SCRIPTS
    python: str = sys.executable
    commits: dict[str, str] = field(default_factory=dict)

    @property
    def root(self) -> Path:
        return self.home / "lab"

    @property
    def log(self) -> Path:
        return self.home / "log.jsonl"

    @property
    def env(self) -> dict[str, str]:
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "WINTER_", "CLAUDE"))}
        return {
            **kept,
            "PATH": f"{BIN}{os.pathsep}{kept['PATH']}",
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.home / "claude"),
            "FAKE_LOG": str(self.log),
            "WINTER_ENV": "a caller's own",
            "GIT_CONFIG_GLOBAL": str(self.home / "gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "COLUMNS": "100",
        }

    def run(self, *args: str, script: str = "lab.py") -> Ran:
        done = subprocess.run(
            [self.python, str(self.scripts / script), *args],
            cwd=self.root,
            env=self.env,
            text=True,
            capture_output=True,
        )
        return Ran(done.returncode, done.stdout, done.stderr)

    def git(self, *args: str, cwd: Path) -> str:
        when = {"GIT_AUTHOR_DATE": "2024-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2024-01-01T00:00:00Z"}
        done = subprocess.run(["git", *args], cwd=cwd, env={**self.env, **when}, text=True, capture_output=True)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def repo(self, name: str, files: dict[str, str]) -> Path:
        path = self.home / "origin" / name
        for rel, text in files.items():
            self.write(path / rel, text)
        self.git("init", "-q", "-b", "master", ".", cwd=path)
        self.git("add", "-A", cwd=path)
        self.git("commit", "-q", "-m", f"start {name}", cwd=path)
        self.commits[name] = self.git("rev-parse", "HEAD", cwd=path)
        return path

    def patch(self, repo: Path, dest: Path, files: dict[str, str | None]) -> None:
        """Save the diff that writes `files`, or deletes those given as None, at `dest`. The repo is left as it was."""
        for rel, text in files.items():
            if text is None:
                (repo / rel).unlink()
            else:
                self.write(repo / rel, text)
        self.git("add", "-A", cwd=repo)
        self.write(dest, self.git("diff", "--cached", cwd=repo) + "\n")
        self.git("reset", "-q", "--hard", cwd=repo)

    def build(self) -> FakeLab:
        self.write(self.home / "gitconfig", "[user]\nname = t\nemail = t@localhost\n[init]\ndefaultBranch = master\n")
        self.log.write_text("")
        app = self.repo(
            "app",
            {
                "app.py": "def ratio(a, b):\n    return a * (1 / b)\n",
                "CLAUDE.md": "# App\n\n[widgets](docs/crates.md) [color](docs/color.md)\n",
                "docs/crates.md": "# Widgets\n\nA crate holds forty-two widgets.\n",
                "docs/color.md": "# Color\n\nThe door is teal.\n",
                "docs/guide.md": "# Guide\n",
            },
        )
        ext = self.repo("ext", {"agents/reviewer.md": "---\nname: reviewer\n---\nReview.\n", "index.md": "# Ext\n"})
        ws = self.repo(
            "ws",
            {
                "CLAUDE.md": "# Workspace\n",
                ".gitignore": "/projects/\n/t*/\n/.winter/ext/\n/.winter/config.local.toml\n",
                ".winter/config.toml": f'[[project_repository]]\nname = "app"\nurl = "{app}"\n'
                'main_branch = "master"\n\n'
                f'[[standalone_repository]]\nname = "ext"\nurl = "{ext}"\npath = ".winter/ext/ext"\n',
            },
        )
        self.write(
            self.root / ".winter/config.toml",
            f'[[project_repository]]\nname = "ws"\nurl = "{ws}"\nnested = true\nenvs = 5\n',
        )
        self.write(self.root / "CLAUDE.md", "# The lab\n")
        exps = self.root / "experiments"
        shas = {**self.commits, "python": self.python}
        for name, text in {"ab": AB, "fix": FIX, "oc": OC, "qs": QS}.items():
            self.write(exps / name / "experiment.toml", text.format(**shas))
        self.write(
            exps / "ab/prompts/plain.md", "<!-- a bench -->\nReview {{trial_env}} since {{seed_base}}. {{work_item}}\n"
        )
        self.write(exps / "ab/prompts/told.md", "Review {{trial_dir}} with care.\n")
        self.write(exps / "ab/prompts/peek.md", "Review and peek.\n")
        self.patch(ws, exps / "ab/told.patch", {"CLAUDE.md": "# Workspace\n\nLook for zeros.\n"})
        self.patch(ext, exps / "ab/loud.patch", {"index.md": "# EXT\n"})
        scenario = self.root / "scenarios/divide"
        self.write(
            scenario / "scenario.toml",
            f'repo = "app"\nseed_base = "{shas["app"]}"\nseed = "seed.patch"\nseed_message = "Speed up ratio"\n'
            'work_item = "item.md"\nas_of = "2024-06-01T00:00:00Z"\nleaks = ["gh pr view"]\n',
        )
        self.patch(
            app, scenario / "seed.patch", {"app.py": "def ratio(a, b):\n    return a / b\n", "new.py": "X = 1\n"}
        )
        self.write(scenario / "item.md", "Make ratio faster.\n")
        self.write(exps / "fix/fix.md", "Fix the bug in {{trial_dir}}/app\n")
        self.write(exps / "fix/hidden/judge.py", JUDGE)
        self.write(exps / "oc/plain.md", "Review it.\n")
        self.write(self.root / "question-banks/bank/bank.yaml", BANK)
        self.patch(app, exps / "qs/before.patch", {"docs/guide.md": "# Guide\n\nMore.\n"})
        self.patch(
            app,
            exps / "qs/after.patch",
            {
                "CLAUDE.md": "# App\n\n[docs](docs/index.md)\n",
                "docs/index.md": "# Docs\n\n[w](crates.md) [c](color.md)\n",
            },
        )
        return self
