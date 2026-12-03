from __future__ import annotations

import os

from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.runtime.launch.commands import run_supervision


def run(method: str, arguments: list[str]) -> int:
    if method not in {"run", "policy", "judge"}:
        raise ValueError(f"Unknown supervision command: {method}")
    if method == "run" and "--config" in arguments:
        return _run_configured(arguments)
    return run_supervision(method, arguments)


def _run_configured(arguments: list[str]) -> int:
    environment = os.environ.copy()
    config_index = arguments.index("--config")
    if config_index + 1 >= len(arguments):
        raise ValueError("--config requires a path")

    config_path = arguments[config_index + 1]
    config = PipelineConfig.load(config_path)
    extra_arguments = arguments[:config_index] + arguments[config_index + 2 :]
    if config.services or config.bindings:
        raise ValueError(
            "The CLI runners do not consume "
            "service bindings. Use runtime.services.assembly.build_services(config) with EpisodeRunner.from_services()."
        )

    if config.agent.get("policy_family") == "icl":
        from robouse_rsi.cli.commands.run import icl as run_icl
        from robouse_rsi.runtime.launch.icl_arguments import config_arguments

        execution_flags = {"--dry-run", "--preflight", "--capture-only"}
        if any(argument not in execution_flags for argument in extra_arguments):
            raise ValueError(
                "Configure ICL in the JSON; only execution-mode flags may follow --config"
            )
        return run_icl(config_arguments(config) + extra_arguments)

    if config.context.get("strategy") == "icl":
        raise ValueError(
            "ICL context requires agent.policy_family=icl; the legacy VLA runner does not consume ModelContext"
        )

    launch_arguments = config.command_arguments() + extra_arguments
    environment.update(config.environment())
    return run_supervision("run", launch_arguments, environment=environment)
