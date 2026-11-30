"""Launch a PyRUA-Lean attempt using the existing RoboDojo evaluation host."""

import json
import os
import subprocess

from robouse_rsi.config.pyrualean import PyRUALeanConfig
from robouse_rsi.config.python_cells_source import verify_source
from robouse_rsi.utils.paths import PROJECT_ROOT


def check_policy(config_path, config):
    if not config.policy_python.is_file():
        raise FileNotFoundError(f"Install the policy environment: {config.policy_python}")
    command = [
        str(config.policy_python),
        "-m",
        "robouse_rsi.cli.main",
        getattr(config, "worker_command", "pyrualean-worker"),
        "--config",
        str(config_path),
        "--check",
    ]
    environment = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT), "PYTHONNOUSERSITE": "1"}
    environment.pop("PYTHONHOME", None)
    completed = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return json.loads(completed.stdout)


def run_from_options(args):
    from robouse_rsi.runtime.launch.code_policy import run

    config = PyRUALeanConfig.load(args.config)
    return run(
        args,
        preset="pyrualean",
        config=config,
        source=verify_source(),
        check=lambda: check_policy(args.config.resolve(), config),
    )
