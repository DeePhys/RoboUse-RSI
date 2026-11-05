"""Top-level orchestration outside benchmark implementations."""

from __future__ import annotations

import os

from openrsi.config.pipeline import PipelineConfig
from openrsi.utils.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT


def run(method: str, arguments: list[str]) -> int:
    if method == "summary":
        from openrsi.cli.analysis_commands import paired as main

        return main(arguments)
    if method == "policy" and "--config" in arguments:
        from openrsi.cli.serve_commands import policy as main

        return main(arguments)
    if method == "run" and arguments and arguments[0] == "benchmark":
        from openrsi.cli.run_commands import benchmark as run_benchmark

        return run_benchmark(arguments[1:])
    if method == "run" and arguments and arguments[0] == "icl":
        from openrsi.cli.run_commands import icl as run_icl

        options = arguments[1:]
        if arguments[0] == "icl" and not any(
            arg.split("=", 1)[0] == "--memory-strategy" for arg in options
        ):
            options = [*options, "--memory-strategy", "full"]
        return run_icl(options)
    if method not in {"run", "policy", "judge", "summary"}:
        raise ValueError(f"unknown runtime method: {method}")
    environment = os.environ.copy()
    if method == "run" and "--config" in arguments:
        index = arguments.index("--config")
        if index + 1 >= len(arguments):
            raise ValueError("--config requires a path")
        config = PipelineConfig.load(arguments[index + 1])
        remaining = arguments[:index] + arguments[index + 2 :]
        if config.services or config.bindings:
            raise ValueError(
                "The CLI runners do not consume "
                "service bindings. Use runtime.services.assembly.build_services(config) with EpisodeRunner.from_services()."
            )
        if config.agent.get("policy_family") == "icl":
            from openrsi.cli.run_commands import icl as run_icl
            from openrsi.config.icl_arguments import config_arguments

            if any(arg not in {"--dry-run", "--preflight", "--capture-only"} for arg in remaining):
                raise ValueError(
                    "Configure ICL in the JSON; only execution-mode flags may follow --config"
                )
            return run_icl(config_arguments(config) + remaining)
        if config.context.get("strategy") == "icl":
            raise ValueError(
                "ICL context requires agent.policy_family=icl; the legacy VLA runner does not consume ModelContext"
            )
        arguments = config.command_arguments() + remaining
        environment.update(config.environment())
    from openrsi.runtime.launch.commands import run_legacy

    return run_legacy(method, arguments, environment=environment)
