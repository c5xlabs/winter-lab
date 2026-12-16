"""`IWriteGit` over the git command line."""

from __future__ import annotations

import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from core.git import FileEdit, Identity, IWriteGit
from core.process_runner import IProcessRunner, ProcessResult

SLOW = 900
VERY_SLOW = 1800


class CliGit:
    """Runs git. Every git command line in the driver is written here."""

    def __init__(self, runner: IProcessRunner, environ: Mapping[str, str]) -> None:
        self._runner = runner
        self._environ = environ

    # reading

    def resolve(self, repo: Path, revision: str) -> str:
        return self._git(repo, "rev-parse", f"{revision}^{{commit}}")

    def has_commit(self, repo: Path, revision: str) -> bool:
        return self._try(repo, "cat-file", "-e", f"{revision}^{{commit}}").ok

    def tree(self, repo: Path) -> str:
        return self._git(repo, "rev-parse", "HEAD^{tree}")

    def file_at(self, repo: Path, commit: str, path: str) -> str | None:
        shown = self._try(repo, "show", f"{commit}:{path}")
        return shown.stdout if shown.ok else None

    def files_containing(self, repo: Path, commit: str, phrase: str) -> list[str]:
        hits = self._try(repo, "grep", "-F", "-i", "-l", "-e", phrase, commit).stdout.split()
        return [hit.split(":", 1)[1] for hit in hits]

    def mainline_at(self, repo: Path, instant: str) -> str | None:
        head = self._try(repo, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD").stdout.strip()
        return (
            self._git(repo, "rev-list", "-1", "--first-parent", f"--before={instant}", head or "origin/master") or None
        )

    def commit_date(self, repo: Path, commit: str) -> str:
        return self._git(repo, "log", "-1", "--format=%cI", commit)

    def count_since(self, repo: Path, instant: str) -> int:
        return len(self._git(repo, "log", "--all", "--oneline", f"--since={instant}").splitlines())

    def count_after(self, repo: Path, base: str) -> int:
        return int(self._git(repo, "rev-list", "--count", f"{base}..HEAD") or 0)

    def untracked(self, repo: Path) -> set[str]:
        lines = self._try(repo, "status", "--porcelain").stdout.splitlines()
        return {line[3:] for line in lines if line.startswith("?? ")}

    def is_changed(self, repo: Path) -> bool:
        return bool(self._git(repo, "status", "--porcelain"))

    # writing

    def fetch(self, repo: Path) -> None:
        self._git(repo, "fetch", "-q", "origin", timeout=SLOW)

    def mirror(self, url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._git(None, "clone", "-q", "--bare", url, str(dest), timeout=VERY_SLOW)

    def refresh_mirror(self, repo: Path) -> None:
        self._git(repo, "fetch", "-q", "origin", "+refs/heads/*:refs/heads/*", timeout=VERY_SLOW)

    def build_tree(self, repo: Path, base: str, patches: Sequence[Path], edits: Sequence[FileEdit] = ()) -> str:
        with tempfile.TemporaryDirectory() as scratch:
            index = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
            self._git(repo, "read-tree", base, env=index)
            for patch in patches:
                self._git(repo, "apply", "--cached", str(patch), env=index)
            for edit in edits:
                shown = self._try(repo, "show", f":{edit.path}", env=index)
                shown.require()
                blob = self._git(repo, "hash-object", "-w", "--stdin", stdin=edit.rewrite(shown.stdout))
                self._git(repo, "update-index", "--cacheinfo", f"100644,{blob},{edit.path}", env=index)
            return self._git(repo, "write-tree", env=index)

    def commit_tree(self, repo: Path, tree: str, message: str, who: Identity, parent: str | None = None) -> str:
        above = ["-p", parent] if parent else []
        return self._git(repo, "commit-tree", tree, *above, "-m", message, env=_signed(who))

    def set_branch(self, repo: Path, name: str, commit: str) -> None:
        self._git(repo, "branch", "-f", name, commit)

    def delete_branch(self, repo: Path, name: str) -> None:
        self._git(repo, "branch", "-D", name)

    def serve(self, bare: Path, branch: str, commit: str, objects_of: Path) -> None:
        if not bare.exists():
            bare.parent.mkdir(parents=True, exist_ok=True)
            self._git(None, "init", "-q", "--bare", "-b", branch, str(bare))
        info = bare / "objects" / "info"
        info.mkdir(parents=True, exist_ok=True)
        (info / "alternates").write_text(str((objects_of / "objects").resolve()) + "\n")
        self._git(bare, "update-ref", f"refs/heads/{branch}", commit)
        self._git(bare, "symbolic-ref", "HEAD", f"refs/heads/{branch}")

    def stage(self, repo: Path, paths: Sequence[str] | None = None) -> None:
        self._git(repo, "add", *(["-A"] if paths is None else ["--", *paths]), timeout=SLOW)

    def unstage(self, repo: Path) -> None:
        self._git(repo, "reset", "-q")

    def staged_diff(self, repo: Path, base: str | None = None, paths: Sequence[str] = ()) -> str:
        return self._git(repo, "diff", "--cached", *([base] if base else []), *(["--", *paths] if paths else []))

    def check_out(self, repo: Path, commit: str) -> None:
        self._git(repo, "checkout", "-q", "--detach", commit)
        self._git(repo, "reset", "-q", "--hard", commit)

    def apply_staged(self, repo: Path, patch: Path) -> None:
        # --index: a patch may add files, which a commit of tracked changes alone leaves out.
        self._git(repo, "apply", "--index", str(patch))

    def remove(self, repo: Path, paths: Sequence[str]) -> None:
        self._git(repo, "rm", "-q", "--", *paths)

    def commit(self, repo: Path, message: str, who: Identity) -> None:
        self._git(repo, "commit", "-q", "-m", message, env=_signed(who))

    def start_over(self, repo: Path, branch: str, message: str, who: Identity) -> None:
        self._git(repo, "init", "-q", "-b", branch)
        self.stage(repo)
        self._git(repo, "commit", "-q", "--no-verify", "-m", message, env=_signed(who), timeout=SLOW)

    def discard_changes(self, repo: Path) -> None:
        self._git(repo, "reset", "-q", "--hard")
        self._git(repo, "clean", "-fdq")

    def forget_after(self, repo: Path, cut: str, origin: Path) -> None:
        branch = self._try(repo, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
        if not origin.exists():
            origin.parent.mkdir(parents=True, exist_ok=True)
            self._git(None, "init", "-q", "--bare", str(origin))
        self._git(repo, "push", "-q", "--force", str(origin), f"{cut}:refs/heads/{branch or 'master'}")
        self._git(repo, "checkout", "-q", "-f", *(["-B", branch, cut] if branch else ["--detach", cut]))
        for ref in self._git(repo, "for-each-ref", "--format=%(refname)").splitlines():
            if not branch or ref != f"refs/heads/{branch}":
                self._git(repo, "update-ref", "-d", ref)
        self._git(repo, "remote", "set-url", "origin", str(origin))
        self._git(repo, "fetch", "-q", "--prune", "--no-tags", "origin")
        self._git(repo, "remote", "set-head", "origin", branch or "master")
        self._git(repo, "reflog", "expire", "--expire=now", "--all")
        self._git(repo, "gc", "-q", "--prune=now", timeout=SLOW)

    def _git(
        self,
        repo: Path | None,
        *args: str,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
    ) -> str:
        return self._try(repo, *args, env=env, stdin=stdin, timeout=timeout).require()

    def _try(
        self,
        repo: Path | None,
        *args: str,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        timeout: float | None = None,
    ) -> ProcessResult:
        return self._runner.run(
            ["git", *args], cwd=repo, env={**self._environ, **(env or {})}, stdin=stdin, timeout=timeout
        )


def _signed(who: Identity) -> dict[str, str]:
    env = {
        "GIT_AUTHOR_NAME": who.name,
        "GIT_AUTHOR_EMAIL": who.email,
        "GIT_COMMITTER_NAME": who.name,
        "GIT_COMMITTER_EMAIL": who.email,
    }
    return env if who.when is None else {**env, "GIT_AUTHOR_DATE": who.when, "GIT_COMMITTER_DATE": who.when}


def _conforms_write_git(x: CliGit) -> IWriteGit:
    return x
