"""Locations and integrity of independent benchmarks and simulation libraries."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from robouse_rsi.integrations.benchmarks.loading import benchmark_root
from robouse_rsi.utils.paths import PROJECT_ROOT, bundled_root

CODE = PROJECT_ROOT

ROBODOJO = benchmark_root("robodojo")
ISAACLAB = ROBODOJO / "third_party/IsaacLab"
CUROBO = ROBODOJO / "third_party/curobo"


def source_lock():
    return bundled_root() / "environment/sources/benchmark-dependencies.json"


def verify_submodules(lock_path=None):
    """Verify pinned upstream source content without RoboUse-RSI patches."""
    lock = json.loads(Path(lock_path or source_lock()).read_text())
    checked = []
    for package in lock["packages"]:
        root = CODE / package["path"]
        for relative, expected in package["file_sha256"].items():
            path = root / relative
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError(
                    f"Benchmark dependency missing or changed: {path}; run python environment/setup-benchmarks.py --prepare"
                )
        checked.append({k: package[k] for k in ("name", "path", "commit")})
    return {"schema": lock["schema"], "packages": checked}
