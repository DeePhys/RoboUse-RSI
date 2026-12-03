"""Pinned official PyRUA-Lean and HexaShell LIBERO-PRO entry points."""

import argparse
import json
import sys
from pathlib import Path


def run(argv=None):
    from robouse_rsi.runtime.launch.libero_reference import execute, prepare, verify

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify", "run", "smoke", "batch"))
    parser.add_argument(
        "--root", type=Path, required=True, help="Separate official source checkouts"
    )
    parser.add_argument("--method", choices=("pyrualean", "hexashell"))
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument(
        "--sim-python", type=Path, help="HexaShell's separate simulator interpreter"
    )
    parser.add_argument("--sim-env", type=Path, help="Plain export NAME=value environment file")
    parser.add_argument("--task", type=int, default=0, choices=range(10))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model", default="gpt-6-astra")
    parser.add_argument("--reasoning", default="high")
    parser.add_argument("--api-base")
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY")
    parser.add_argument("--runtime", choices=("openai", "codex"), default="openai")
    parser.add_argument("--max-turns", type=int, default=40)
    parser.add_argument("--budget-s", type=float, default=7200)
    parser.add_argument("--max-steps", type=int, help="PyRUA-Lean only; official default 10000")
    parser.add_argument("--skills", action="store_true", help="HexaShell's public task skills")
    parser.add_argument("--vla-endpoint", help="PyRUA-Lean shared Pi0.5 host:port")
    parser.add_argument("--sam3-endpoint", help="PyRUA-Lean shared SAM3 host:port")
    parser.add_argument("--sam3-url", default="http://127.0.0.1:18300", help="HexaShell SAM3 URL")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--seed-count", type=int, default=25, help="batch: seeds from --seed")
    parser.add_argument(
        "--shard-index", type=int, default=0, help="batch: independent worker index"
    )
    parser.add_argument(
        "--shard-count", type=int, default=1, help="batch: total independent workers"
    )
    parser.add_argument(
        "--attempts", type=int, default=3, help="batch: infrastructure attempts per case"
    )
    args = parser.parse_args(argv)
    try:
        if args.action == "prepare":
            print(json.dumps(prepare(args.root), indent=2))
            return 0
        if args.action == "verify":
            print(json.dumps(verify(args.root), indent=2))
            return 0
        if args.method is None or args.output is None:
            parser.error("run, smoke and batch require --method and --output")
        if args.action == "batch":
            from robouse_rsi.runtime.launch.libero_reference_batch import run_batch

            return run_batch(args)
        return execute(args)
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        parser.error(str(exc))
