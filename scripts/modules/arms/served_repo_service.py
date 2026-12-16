"""Serves an experiment's `[[repo]]` variants from the lab instead of their remotes."""

from __future__ import annotations

import logging
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from core.errors import LabError
from core.git import Identity, IWriteGit
from modules.arms.arm_layout import ArmLayout
from modules.arms.pins import IPinsRepository, Pins
from modules.arms.settings import ArmSettings, ServedRepo
from modules.arms.source_service import SourceService
from modules.arms.workspace_files import CONFIG

logger = logging.getLogger(__name__)
PLAIN = "base"  # the variant every served repo has, carrying only what all its variants share
EPOCH = "2000-01-01T00:00:00+0000"  # a fixed instant, so a parentless commit's sha depends on its tree alone


@dataclass(frozen=True)
class Variant:
    url: str
    commit: str


@dataclass(frozen=True)
class Served:
    """A repo as the lab serves it. A standalone is pinned by commit; a project repo follows its main branch."""

    is_standalone: bool
    variants: Mapping[str, Variant]


@dataclass(frozen=True)
class _Origin:
    """Where a served repo comes from in the workspace's config."""

    is_standalone: bool
    url: str
    base: str
    branch: str


class ServedRepoService:
    """Builds one bare repo per variant of each served repo.

    - A pinned standalone becomes the pinned commit's tree, patched, as one parentless commit on `master`.
    - A project repo gets one commit on top of its base, on its main branch: its history stays, because agents read it.
      Every variant carries one, the plain one too, so every arm's history has the same shape.

    Each commit's identity and date are fixed, so a rebuild on any machine yields the same sha; one that differs from
    what was recorded stops. The bare repos' paths name neither the experiment nor the variant, and they borrow their
    objects from the repo's cache, so a large repo is stored once."""

    def __init__(
        self, settings: ArmSettings, layout: ArmLayout, source: SourceService, git: IWriteGit, pins: IPinsRepository
    ) -> None:
        self._settings = settings
        self._layout = layout
        self._source = source
        self._git = git
        self._pins = pins

    def rebuild(self) -> dict[str, Served]:
        """Every served repo, from a current source checkout."""
        if (pins := self._pins.pins()) is None:
            raise LabError("run `lab.py pin` first: a served repo is cut at its pin")
        self._source.refresh()
        return self.build(pins)

    def build(self, pins: Pins) -> dict[str, Served]:
        """Every served repo, by name. The layout's source checkout must be there and current."""
        config = tomllib.loads(self._git.file_at(self._layout.source, pins.base, CONFIG) or "")
        recorded = self._pins.served()
        out = {}
        for repo in self._settings.served:
            origin = self._origin(repo, pins, config)
            cache, base = self._cached(repo, origin)
            variants = {}
            for variant, patch in {PLAIN: None, **repo.variants}.items():
                commit = self._commit(repo, origin, cache, base, patch)
                if (want := recorded.get(repo.name, {}).get(variant)) and want != commit:
                    raise LabError(
                        f"{repo.name} variant {variant} rebuilt as {commit[:12]}, recorded {want[:12]}: its patch or "
                        "its base changed; an experiment with trials never changes either"
                    )
                bare = self._layout.served(repo.name, variant)
                self._git.serve(bare, origin.branch, commit, objects_of=cache)
                variants[variant] = Variant(f"file://{bare}", commit)
            out[repo.name] = Served(origin.is_standalone, variants)
        shas = {name: {v: built.commit for v, built in served.variants.items()} for name, served in out.items()}
        if shas != recorded:
            self._pins.save_served({**recorded, **shas})
        logger.info("serving %s", shas)
        return out

    def variant(self, arm: str, repo: str) -> str | None:
        """The variant an arm gets of a repo; `None` when the lab does not serve the repo."""
        if not any(r.name == repo for r in self._settings.served):
            return None
        return self._settings.plans[arm].variants.get(repo, PLAIN)

    def bench_commit(self, arm: str) -> str:
        """The commit an arm's bench repo starts from: the seed base, or the arm's variant of it where the lab serves
        the bench repo."""
        repo = self._settings.bench_repo
        if (variant := self.variant(arm, repo)) is None:
            return self._settings.seed_base
        return self._pins.served()[repo][variant]

    def _origin(self, repo: ServedRepo, pins: Pins, config: Mapping) -> _Origin:
        standalones = {r["name"]: r for r in config.get("standalone_repository", [])}
        projects = {r["name"]: r for r in config.get("project_repository", []) if r.get("name")}
        if repo.name in standalones and repo.name in pins.extensions:
            return _Origin(True, standalones[repo.name]["url"], pins.extensions[repo.name], "master")
        if repo.name in projects:
            project = projects[repo.name]
            base = repo.base or (self._settings.seed_base if repo.name == self._settings.bench_repo else None)
            if not base:
                raise LabError(
                    f"[[repo]] {repo.name}: a project repo that is not the bench repo needs `base`, the commit its "
                    "variants are cut on"
                )
            return _Origin(
                False, project["url"], base, project.get("main_branch") or config.get("main_branch") or "main"
            )
        raise LabError(
            f"[[repo]] {repo.name}: only a pinned standalone or a named [[project_repository]] of the workspace can be "
            "served locally"
        )

    def _cached(self, repo: ServedRepo, origin: _Origin) -> tuple[Path, str]:
        """The lab's mirror of the repo, holding the base commit, and that commit in full."""
        cache = self._layout.cache(repo.name)
        if not cache.exists():
            self._git.mirror(origin.url, cache)
        if not self._git.has_commit(cache, origin.base):
            self._git.refresh_mirror(cache)
        return cache, self._git.resolve(cache, origin.base)

    def _commit(self, repo: ServedRepo, origin: _Origin, cache: Path, base: str, patch: str | None) -> str:
        if not origin.is_standalone and not repo.variants and not repo.patch:
            # Nothing to carry and no other variant to match in shape: serve the real commit, not an empty one an agent
            # would read in `git log` above it.
            return base
        patches = [self._settings.experiment_dir / p for p in (repo.patch, patch) if p]
        tree = self._git.build_tree(cache, base, patches)
        if origin.is_standalone:
            return self._git.commit_tree(cache, tree, repo.name, Identity("winter", "winter@localhost", EPOCH))
        # It sits on real history an agent reads with `git log`, so it looks like the commits below it, dated as its
        # base, which is still the same sha on any machine.
        who = Identity.parse(repo.author, when=self._git.commit_date(cache, base))
        return self._git.commit_tree(cache, tree, repo.message, who, parent=base)
