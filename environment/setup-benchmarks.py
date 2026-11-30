"""Prepare or verify the pinned RoboDojo, IsaacLab and cuRobo sources."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from robouse_rsi.integrations.benchmarks.dependencies import verify_submodules  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare",
        action="store_true",
        help="Initialize submodules and remove known legacy patches",
    )
    args = parser.parse_args(argv)
    if args.prepare:
        subprocess.run(
            ["git", "submodule", "update", "--init", "--recursive", "third_party/RoboDojo"],
            cwd=ROOT,
            check=True,
        )
        subprocess.run(
            [sys.executable, str(ROOT / "environment/migrations/restore-benchmark-sources.py")],
            check=True,
        )
    print(json.dumps(verify_submodules(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
