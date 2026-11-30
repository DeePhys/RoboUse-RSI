"""Select isolated benchmark runtimes without changing third-party sources."""

import json
import os
import sys
from importlib.metadata import PackageNotFoundError, version

from robouse_rsi.utils.paths import PROJECT_ROOT, bundled_root


def profile(name):
    manifest = bundled_root() / "environment/benchmarks/benchmark-runtimes.json"
    return json.loads(manifest.read_text())[name]


def simulator_python(name="robodojo", explicit=None):
    """Explicit settings win; never silently fall back to an incompatible controller."""
    selected = (
        explicit
        or os.environ.get(f"{name.upper()}_PYTHON")
        or os.environ.get("ROBOUSE_RSI_SIM_PYTHON")
    )
    if selected:
        return str(selected)
    candidates = [PROJECT_ROOT / relative for relative in profile(name)["interpreters"]]
    return str(next((path for path in candidates if path.is_file()), candidates[0]))


def validate_runtime(name="robodojo"):
    """Check this worker before importing IsaacLab or starting a GPU application."""
    settings = profile(name)
    problems = []
    required = tuple(settings["python"])
    if sys.version_info[:2] != required:
        problems.append(
            f"Python {sys.version_info.major}.{sys.version_info.minor}; need {'.'.join(map(str, required))}"
        )
    for package, release in settings["distributions"].items():
        try:
            actual = version(package)
        except PackageNotFoundError:
            actual = "missing"
        expected = ".".join(map(str, release))
        if actual != expected and not actual.startswith(expected + "."):
            problems.append(f"{package} {actual}; need {expected}.x")
    if problems:
        raise RuntimeError(
            f"Unsupported {name} runtime: {'; '.join(problems)}. "
            f"Use {settings['install']} and select its interpreter via --sim-python, "
            f"{name.upper()}_PYTHON or ROBOUSE_RSI_SIM_PYTHON. "
            "Direct serve commands must run with that interpreter. Third-party sources are not patched."
        )
