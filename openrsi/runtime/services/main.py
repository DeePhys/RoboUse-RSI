"""Launch an OpenRSI monitoring adapter around an official environment."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[3]


def run(arguments: list[str]) -> int:
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT), environment.get("PYTHONPATH")))
    )
    return subprocess.run(
        ["bash", str(ROOT / "openrsi/runtime/services/launch.sh"), *arguments],
        cwd=ROOT,
        env=environment,
    ).returncode


def main(argv: list[str] | None = None) -> int:
    return run(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())
