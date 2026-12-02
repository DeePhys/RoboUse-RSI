from __future__ import annotations

import os

from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.utils.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT


def run(method: str, arguments: list[str]) -> int:
    if method not in {"run", "policy", "judge", "summary"}:
        raise ValueError(f"unknown runtime method: {method}")

    if method == "summary":
        from robouse_rsi.cli.commands.analysis import paired

        return paired(arguments)
    if method == "policy" and "--config" in arguments:
        from robouse_rsi.cli.commands.serve import policy as serve_policy

        return serve_policy(arguments)

    if method == "run":
        subcommand = arguments[0] if arguments else None
        if subcommand == "benchmark":
            from robouse_rsi.cli.commands.run import benchmark as run_benchmark

            return run_benchmark(arguments[1:])
        if subcommand == "icl":
            return _run_icl(arguments[1:])
        if "--config" in arguments:
            return _run_configured(arguments)

    from robouse_rsi.runtime.launch.commands import run_legacy

    return run_legacy(method, arguments, environment=os.environ.copy())


def _run_icl(arguments: list[str]) -> int:
    from robouse_rsi.cli.commands.run import icl as run_icl

    has_memory_strategy = any(
        argument.split("=", 1)[0] == "--memory-strategy" for argument in arguments
    )
    if not has_memory_strategy:
        arguments = [*arguments, "--memory-strategy", "full"]
    return run_icl(arguments)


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
        from robouse_rsi.config.icl_arguments import config_arguments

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
    from robouse_rsi.runtime.launch.commands import run_legacy

    return run_legacy("run", launch_arguments, environment=environment)
