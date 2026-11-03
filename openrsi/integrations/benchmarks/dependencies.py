"""Locations and integrity of independent benchmarks and simulation libraries."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openrsi.integrations.benchmarks.loading import benchmark_root
from openrsi.utils.paths import PROJECT_ROOT

CODE = PROJECT_ROOT

ROBODOJO = benchmark_root("robodojo")
ISAACLAB = ROBODOJO / "third_party/IsaacLab"
CUROBO = ROBODOJO / "third_party/curobo"


def verify_submodules(lock_path=None):
    """Verify source content, including reviewed benchmark integration patches."""
    lock = json.loads(
        Path(lock_path or CODE / "openrsi/config/benchmark-dependencies.json").read_text()
    )
    checked = []
    for package in lock["packages"]:
        root = CODE / package["path"]
        for relative, expected in package["file_sha256"].items():
            path = root / relative
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError(
                    f"Benchmark dependency missing or changed: {path}; run environment/setup-benchmarks.py"
                )
        checked.append({k: package[k] for k in ("name", "path", "commit")})
    return {"schema": lock["schema"], "packages": checked}
