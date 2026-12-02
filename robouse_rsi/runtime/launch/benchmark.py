"""Select and launch the isolated interpreter for a benchmark adapter."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from robouse_rsi.config.benchmark_runtime import simulator_python
from robouse_rsi.integrations.benchmarks.loading import BENCHMARKS
from robouse_rsi.utils.paths import PROJECT_ROOT as ROOT


def run_benchmark(arguments):
    if not arguments or arguments[0] not in BENCHMARKS:
        raise ValueError(f"Benchmark required: {', '.join(BENCHMARKS)}")
    name, *options = arguments
    dry_run = "--dry-run" in options
    options = [arg for arg in options if arg != "--dry-run"]
    isolated = ROOT / ".venvs" / name / "bin/python"
    python = (
        os.environ.get(f"{name.upper()}_PYTHON")
        or os.environ.get("ROBOUSE_RSI_PYTHON")
        or str(isolated if isolated.is_file() else ROOT / ".venv/bin/python")
    )
    if name == "robodojo":
        python = simulator_python(
            explicit=os.environ.get("ROBODOJO_PYTHON")
            or os.environ.get("ROBOUSE_RSI_SIM_PYTHON")
            or os.environ.get("ROBOUSE_RSI_PYTHON")
        )
    route = ["serve", "robodojo"] if name == "robodojo" else ["evaluate", "policy"]
    if "--smoke-test" in options:
        if name == "robodojo":
            raise ValueError("Use --capture-only for RoboDojo")
        options.remove("--smoke-test")
        route = ["smoke"]
    command = [python, "-m", "robouse_rsi.cli.main", *route, *options]
    if name != "robodojo":
        command += ["--benchmark", name]
    if name == "robodojo" and "--rollout" not in options:
        command += ["--rollout", "policy"]
    if dry_run:
        print(
            json.dumps({"backend": "robouse_rsi", "benchmark": name, "command": command}, indent=2)
        )
        return 0
    environment = {**os.environ, "PYTHONPATH": str(ROOT)}
    # Invoking a venv Python directly does not activate its companion executables.
    python_bin = Path(shutil.which(python) or python).absolute().parent
    environment["PATH"] = os.pathsep.join((str(python_bin), environment.get("PATH", "")))
    return subprocess.run(command, cwd=ROOT, env=environment).returncode
