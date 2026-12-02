"""Command-line options for current robot cells and the earlier Shell preset."""

import argparse
import json
from pathlib import Path

from robouse_rsi.config.paths import data_root
from robouse_rsi.utils.paths import PACKAGE_ROOT, PROJECT_ROOT, external_assets


def run(argv=None):
    parser = argparse.ArgumentParser(
        description="Run HexaShell through RoboUse-RSI's RoboDojo host."
    )
    parser.add_argument("--mode", choices=("cells", "shell"), default="cells")
    parser.add_argument("--config", type=Path)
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
    parser.add_argument(
        "--max-steps",
        type=int,
        help="Optional reduced smoke-test budget; never increases the native limit",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate source/config and preview the simulator command",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="Check the selected tools and dependencies without simulation",
    )
    mode.add_argument(
        "--capture-only",
        action="store_true",
        help="Load the native scene and public observations; no model/actions/score",
    )
    args = parser.parse_args(argv)
    if args.config is None:
        args.config = (
            PACKAGE_ROOT / "methods/hexa_shell/settings.yaml"
            if args.mode == "cells"
            else external_assets() / "robouse_rsi/config/hexashell.example.json"
        )
    if args.mode == "cells":
        from robouse_rsi.runtime.launch.robot_cells import run_from_options
    else:
        from robouse_rsi.runtime.launch.hexashell import run_from_options

    result = run_from_options(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("completed", True) else 1
