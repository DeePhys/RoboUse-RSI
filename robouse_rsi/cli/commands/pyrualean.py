import argparse
import json
from pathlib import Path

from robouse_rsi.cli.arguments import add_policy_worker_arguments, add_robodojo_episode_arguments
from robouse_rsi.utils.paths import PACKAGE_ROOT


def run(argv=None):
    parser = argparse.ArgumentParser(
        description="Run PyRUA-Lean cells on RoboUse-RSI's RoboDojo host"
    )
    parser.add_argument(
        "--config", type=Path, default=PACKAGE_ROOT / "methods/pyrua_lean/settings.yaml"
    )
    add_robodojo_episode_arguments(
        parser, max_steps_help="Reduce the native budget for a smoke test"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate source and preview launch")
    mode.add_argument(
        "--check", action="store_true", help="Import owned cells in the policy environment"
    )
    mode.add_argument(
        "--capture-only", action="store_true", help="No model, SAM3, actions or score"
    )
    args = parser.parse_args(argv)
    from robouse_rsi.runtime.launch.pyrualean import run_from_options

    result = run_from_options(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("completed", True) else 1


def worker(argv=None):
    parser = argparse.ArgumentParser(description="Internal PyRUA-Lean policy worker")
    add_policy_worker_arguments(parser)
    args = parser.parse_args(argv)
    if args.check:
        from robouse_rsi.config.execution.policies.pyrualean import PyRUALeanConfig
        from robouse_rsi.runtime.validation.code_policy import check_dependencies

        PyRUALeanConfig.load(args.config)
        print(json.dumps(check_dependencies()))
        return 0
    if args.fd is None or args.output is None:
        parser.error("--fd and --output are required for an episode")
    from robouse_rsi.execution.code.native.worker import serve

    return serve(args.config, args.fd, args.output, capture_only=args.capture_only)
