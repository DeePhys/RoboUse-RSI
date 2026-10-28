"""Launch official benchmark evaluation entrypoints from ``third_party``."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
OFFICIAL_ROOTS = {
    "robodojo": ROOT / "third_party" / "RoboDojo",
    "robotwin": ROOT / "third_party" / "RoboTwin",
}


def run(arguments: list[str]) -> int:
    if not arguments:
        raise ValueError("benchmark name is required: robodojo or robotwin")
    benchmark, *official_arguments = arguments
    root = OFFICIAL_ROOTS.get(benchmark)
    if root is None:
        raise ValueError(f"unsupported benchmark: {benchmark}")
    entrypoint = root / "scripts" / "eval_policy.sh"
    if not entrypoint.is_file():
        raise FileNotFoundError(
            f"official {benchmark} entrypoint is missing: {entrypoint}; "
            f"initialize the third_party submodule and configure its environment"
        )
    dry_run = "--dry-run" in official_arguments
    official_arguments = [argument for argument in official_arguments if argument != "--dry-run"]
    command = ["bash", str(entrypoint), *official_arguments]
    if dry_run:
        print(" ".join(command))
        return 0
    environment = os.environ.copy()
    python_variable = "ROBODOJO_PYTHON" if benchmark == "robodojo" else "ROBOTWIN_PYTHON"
    interpreter = environment.get(python_variable)
    if interpreter:
        interpreter_path = Path(interpreter).expanduser().resolve()
        if not interpreter_path.is_file():
            raise FileNotFoundError(f"{python_variable} is not an executable file: {interpreter_path}")
        environment["PATH"] = os.pathsep.join(
            (str(interpreter_path.parent), environment.get("PATH", ""))
        )
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(root), environment.get("PYTHONPATH")))
    )
    return subprocess.run(
        command,
        cwd=root,
        env=environment,
    ).returncode


def main(argv: list[str] | None = None) -> int:
    return run(list(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    raise SystemExit(main())
