"""User launch and internal worker entry points for PyRUA-Lean."""

import argparse
import json
from pathlib import Path

from robouse_rsi.config.paths import data_root
from robouse_rsi.utils.paths import PACKAGE_ROOT, PROJECT_ROOT


def run(argv=None):
    parser = argparse.ArgumentParser(
        description="Run PyRUA-Lean cells on RoboUse-RSI's RoboDojo host"
    )
    parser.add_argument(
        "--config", type=Path, default=PACKAGE_ROOT / "methods/pyrua_lean/settings.yaml"
    )
    parser.add_argument("--task", default="fold_clothes")
    parser.add_argument("--variant", choices=("standard", "random"), default="standard")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--layout", type=int, default=0)
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--data-root", type=Path, default=data_root())
    parser.add_argument(
        "--sim-python", type=Path, default=PROJECT_ROOT / ".venvs/robodojo-cloth/bin/python"
    )
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--max-steps", type=int, help="Reduce the native budget for a smoke test")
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
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--fd", type=int)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--capture-only", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        from robouse_rsi.config.pyrualean import PyRUALeanConfig
        from robouse_rsi.runtime.validation.code_policy import check_dependencies

        PyRUALeanConfig.load(args.config)
        print(json.dumps(check_dependencies()))
        return 0
    if args.fd is None or args.output is None:
        parser.error("--fd and --output are required for an episode")
    from robouse_rsi.execution.code.native.worker import serve

    return serve(args.config, args.fd, args.output, capture_only=args.capture_only)
