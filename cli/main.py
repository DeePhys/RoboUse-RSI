"""Run the RoboICL baseline: python -m cli.main --help."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from benchmark.env_wrapper import doctor
from config.settings import RunConfig
from robot.policy import RoboICLPolicy
from runtime.monitor import run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("plan", "doctor", "check", "capture", "run"):
        child = sub.add_parser(command)
        child.add_argument("--config", type=Path, required=True)
        if command in ("check", "capture", "run"):
            child.add_argument(
                "--output",
                type=Path,
                required=True,
                help="New OpenRSI run directory; never overwrite an existing run",
            )
    args = parser.parse_args(argv)
    try:
        policy = RoboICLPolicy(RunConfig.load(args.config))
        if args.command == "plan":
            result = policy.describe()
            result["note"] = (
                "Configuration only; no API, simulation or environment validation performed."
            )
            code = 0
        elif args.command == "doctor":
            result = doctor(policy)
            code = 0 if result["ok"] else 1
        else:
            result = run(policy, args.output, args.command)
            code = 0 if result["completed"] else (130 if result["returncode"] == 130 else 1)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return code
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"OpenRSI: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
