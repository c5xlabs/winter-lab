"""What the driver takes from the machine it runs on."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class HostConfig:
    """The environment commands inherit, and where each harness keeps its sessions."""

    environ: Mapping[str, str]
    cwd: Path
    claude_config_dir: Path
    opencode_database: Path
    log_level: str

    @classmethod
    def load(cls) -> HostConfig:
        environ, home = dict(os.environ), Path.home()
        return cls(
            environ=environ,
            cwd=Path.cwd().resolve(),
            claude_config_dir=Path(environ.get("CLAUDE_CONFIG_DIR") or home / ".claude"),
            opencode_database=home / ".local/share/opencode/opencode.db",
            log_level=environ.get("LAB_LOG_LEVEL", "WARNING").upper(),
        )
