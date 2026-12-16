"""`IWriteTrialRepository` over files beside each other in the results folder."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from modules.experiment.results_layout import TrialFiles
from modules.experiment.trial_record import TrialRecord
from modules.experiment.trial_repository import IWriteTrialRepository, SavedSession, SavedTrial

COMMON = [f.name for f in dataclasses.fields(TrialRecord) if f.name != "extra"]


class FileTrialRepository:
    """Keeps each trial as a JSON record with its transcript and prompt beside it."""

    def find(self, files: TrialFiles) -> TrialRecord | None:
        return from_json(json.loads(files.record.read_text())) if files.record.exists() else None

    def in_folder(self, folder: Path) -> list[SavedTrial]:
        paths = [p for p in folder.glob("*.json") if re.fullmatch(r"r?\d+", p.stem)]
        return [_saved(p) for p in sorted(paths, key=lambda p: int(p.stem.removeprefix("r")))]

    def under(self, results: Path) -> list[SavedTrial]:
        return [_saved(p) for p in results.rglob("*.json") if re.fullmatch(r"r?\d+", p.stem)]

    def session(self, files: TrialFiles) -> SavedSession | None:
        if not files.transcript.exists():
            return None
        return SavedSession(files.transcript.read_text(), files.export.read_text() if files.export.exists() else "")

    def prompt(self, files: TrialFiles) -> str | None:
        return files.prompt.read_text() if files.prompt.exists() else None

    def transcripts(self, root: Path) -> list[TrialFiles]:
        found = [root] if root.is_file() else sorted(root.rglob("*.transcript.jsonl"))
        return [TrialFiles.beside(p) for p in found]

    def save(self, files: TrialFiles, record: TrialRecord) -> None:
        files.folder.mkdir(parents=True, exist_ok=True)
        _write_json(files.record, {**{name: getattr(record, name) for name in COMMON}, **record.extra})

    def save_extra(self, files: TrialFiles, changed: Mapping[str, Any]) -> None:
        _write_json(files.record, {**json.loads(files.record.read_text()), **changed})

    def save_session(self, files: TrialFiles, session: SavedSession, prompt: str) -> None:
        files.folder.mkdir(parents=True, exist_ok=True)
        files.transcript.write_text(session.transcript)
        files.prompt.write_text(prompt)
        if session.export:
            files.export.write_text(session.export)

    def save_export(self, files: TrialFiles, export: str) -> None:
        files.export.write_text(export)

    def save_readable(self, files: TrialFiles, text: str) -> None:
        files.readable.write_text(text)

    def save_patch(self, files: TrialFiles, patch: str) -> None:
        files.folder.mkdir(parents=True, exist_ok=True)
        files.patch.write_text(patch)

    def save_verdict(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def from_json(data: Mapping[str, Any]) -> TrialRecord:
    """A record as saved by this or an earlier driver, which kept fewer fields."""
    common: dict[str, Any] = {name: data.get(name) for name in COMMON}
    common |= {
        "result": data.get("result") or "",
        "models": data.get("models") or [],
        "strays": data.get("strays") or [],
    }
    common["unpriced_models"] = data.get("unpriced_models") or []
    return TrialRecord(**common, extra={k: v for k, v in data.items() if k not in common})


def _saved(path: Path) -> SavedTrial:
    return SavedTrial(TrialFiles.beside(path), from_json(json.loads(path.read_text())))


def _write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n")


def _conforms_write_trial_repository(x: FileTrialRepository) -> IWriteTrialRepository:
    return x
