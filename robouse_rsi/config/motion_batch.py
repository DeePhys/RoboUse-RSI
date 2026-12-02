# Adapted from RoboProbe (Apache-2.0); see THIRD_PARTY_NOTICES.md#roboprobe.
"""Explicit task/layout lists for native RoboProbe evaluation."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from robouse_rsi.utils.paths import PACKAGE_ROOT

DIMENSIONS = ("Generalization", "Precision", "Long-Horizon", "Memory", "Open")
DEFAULT_MANIFEST = PACKAGE_ROOT / "config/references/roboprobe/smoke.json"


@dataclass(frozen=True)
class TaskSpec:
    name: str
    dimension: str
    layouts: tuple[int, ...]


def load_manifest(path):
    """Require explicit layout IDs; official selections may contain gaps."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != "robouse-rsi-roboprobe/v1":
        raise ValueError("manifest schema_version must be robouse-rsi-roboprobe/v1")
    rows = payload.get("tasks")
    if not isinstance(rows, list) or not rows:
        raise ValueError("manifest tasks must be a non-empty list")
    tasks, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("each task must be a mapping")
        name, dimension, layouts = row.get("name"), row.get("dimension"), row.get("layouts")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ValueError("every task needs a valid benchmark task name")
        if name in seen:
            raise ValueError(f"duplicate task: {name}")
        if dimension not in DIMENSIONS:
            raise ValueError(f"unknown dimension: {dimension!r}")
        if (
            not isinstance(layouts, list)
            or not layouts
            or any(type(x) is not int or x < 0 for x in layouts)
        ):
            raise ValueError("layouts must be a non-empty list of non-negative integers")
        if len(set(layouts)) != len(layouts):
            raise ValueError(f"duplicate layouts for {name}")
        seen.add(name)
        tasks.append(TaskSpec(name, dimension, tuple(layouts)))
    return tuple(tasks)
