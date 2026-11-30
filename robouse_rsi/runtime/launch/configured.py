"""Execute a validated recipe through the stable CLI entrypoint, without a shell."""

from robouse_rsi.runtime.launch.commands import launch_environment
from robouse_rsi.runtime.launch.processes import run_process


def run_configured(config, *, dry_run=False):
    command = [config.python, "-m", "robouse_rsi.cli.main", *config.command_arguments()]
    if dry_run:
        return {
            "command": command,
            "cwd": str(config.cwd),
            "scope": "launch recipe preview; command arguments and native resources are checked when executed",
        }
    if not config.cwd.is_dir():
        raise ValueError(f"Working directory does not exist: {config.cwd}")
    return run_process(command, cwd=config.cwd, env=launch_environment())
