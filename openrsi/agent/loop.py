"""Python entry point for the configured full-episode supervisor.

The paired control/treatment algorithm remains in ``openrsi/failure_detection/driver.sh``;
``SupervisorLoop`` uses the common CLI to construct queues and launch lanes.
"""
from __future__ import annotations

import subprocess

from openrsi.config.runtime import Settings


class SupervisorLoop:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings if settings is not None else Settings.from_env()
        self.settings.validate()

    def command(self, *, dry_run: bool = False) -> list[str]:
        return ["bash", str(self.settings.repo_root / "openrsi" / "runtime" / "run.sh"),
                *self.settings.run_args(dry_run=dry_run)]

    def run(self, *, dry_run: bool = False, check: bool = False) -> subprocess.CompletedProcess:
        """Run the supervisor, or print its complete lane plan with ``dry_run``."""
        return subprocess.run(self.command(dry_run=dry_run), cwd=self.settings.repo_root,
                              env=self.settings.subprocess_env(), check=check)
