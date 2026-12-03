"""Prepare or run the pinned official standard HexaShell on RoboDojo."""

import argparse
import json
from pathlib import Path

from robouse_rsi.runtime.launch.hexashell_reference import (
    execute,
    load_config,
    prepare,
    source_record,
)


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("prepare", "verify", "run"), default="run")
    parser.add_argument(
        "--config",
        default="robouse_rsi/methods/hexa_shell_standard/configs/reference.yaml",
        type=Path,
    )
    parser.add_argument("--task", default="stack_bowls")
    parser.add_argument("--variant", choices=("standard", "random"), default="random")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--layout", type=int, default=5)
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--output", type=Path, default=Path("runs/hexashell-standard"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--script", type=Path, help="Development checks only; excludes model evaluation"
    )
    args = parser.parse_args(argv)
    config = load_config(args.config)
    if args.action == "prepare":
        result = prepare(config["source_root"])
    elif args.action == "verify":
        result = source_record(config["source_root"])
    else:
        result = execute(
            config,
            task=args.task,
            variant=args.variant,
            seed=args.seed,
            layout=args.layout,
            gpu=args.gpu,
            output=args.output,
            dry_run=args.dry_run,
            script=args.script,
        )
    print(json.dumps(result, indent=2))
    return 0
