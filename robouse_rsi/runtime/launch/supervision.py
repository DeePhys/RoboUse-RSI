"""Python entry point for the configured full-episode supervisor.

The paired control/treatment algorithm remains in ``robouse_rsi/runtime/launch/supervision_lane.sh``;
``SupervisorLoop`` uses the common CLI to construct queues and launch lanes.
"""

from __future__ import annotations

import subprocess

from robouse_rsi.config.orchestration.supervision import SupervisionConfig
from robouse_rsi.config.runtime import Settings
from robouse_rsi.runtime.validation.supervision import preflight


class SupervisorLoop:
    def __init__(
        self, settings: Settings | None = None, *, supervision: SupervisionConfig | None = None
    ):
        self.settings = settings if settings is not None else Settings.from_env()
        self.settings.validate()
        self.supervision = supervision
        if supervision is not None:
            supervision.validate(self.settings.engine)

    def environment(self) -> dict[str, str]:
        environment = self.settings.subprocess_env()
        if self.supervision is not None:
            environment.update(self.supervision.environment(self.settings.engine))
        environment["ROBOUSE_RSI_BENCHMARK"] = (
            "robotwin" if self.settings.family == "robotwin" else "robocasa"
        )
        return environment

    def preflight(self) -> dict:
        return preflight(self.settings, self.environment())

    def command(self, *, dry_run: bool = False) -> list[str]:
        return [
            "bash",
            str(self.settings.repo_root / "robouse_rsi/runtime/launch/supervision.sh"),
            *self.settings.run_args(dry_run=dry_run),
        ]

    def run(self, *, dry_run: bool = False, check: bool = False) -> subprocess.CompletedProcess:
        """Run the supervisor, or print its complete lane plan with ``dry_run``."""
        report = self.preflight()
        if not report["ok"]:
            missing = [
                item.get("path", item.get("episode")) for item in report["checks"] if not item["ok"]
            ]
            raise ValueError(f"supervision preflight failed: {missing}")
        return subprocess.run(
            self.command(dry_run=dry_run),
            cwd=self.settings.repo_root,
            env=self.environment(),
            check=check,
        )
