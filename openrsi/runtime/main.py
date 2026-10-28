"""Top-level orchestration outside benchmark implementations."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from openrsi.config.pipeline import PipelineConfig

ROOT = Path(__file__).resolve().parents[2]


def run(method: str, arguments: list[str]) -> int:
    if method not in {"run", "policy", "judge", "summary"}:
        raise ValueError(f"unknown runtime method: {method}")
    environment = os.environ.copy()
    if method == "run" and "--config" in arguments:
        index = arguments.index("--config")
        if index + 1 >= len(arguments):
            raise ValueError("--config requires a path")
        config = PipelineConfig.load(arguments[index + 1])
        remaining = arguments[:index] + arguments[index + 2 :]
        arguments = config.command_arguments() + remaining
        environment.update(config.environment())
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH")))
    )
    completed = subprocess.run(
        ["bash", str(ROOT / "openrsi/runtime/run.sh"), method, *arguments],
        cwd=ROOT,
        env=environment,
    )
    return completed.returncode
