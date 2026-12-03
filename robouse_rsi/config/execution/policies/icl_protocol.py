# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
from __future__ import annotations

from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.paths import ICL_PRESETS, icl_preset_path
from robouse_rsi.integrations.benchmarks.robodojo.task_catalog import (
    load_task as load_benchmark_task,
)
from robouse_rsi.integrations.benchmarks.robodojo.task_catalog import task_names
from robouse_rsi.utils.paths import package_resource


def load_task(name: str, *, overrides_file: str | Path | None = None) -> dict:
    """Combine the benchmark task document with optional RoboICL settings."""
    document = load_benchmark_task(name)
    if overrides_file is None:
        overrides_file = package_resource("robouse_rsi.methods", "robo_icl", "task_overrides.yaml")
    overrides = load_mapping(overrides_file)
    return {**document, **overrides.get(name, {})}


def _validate_task_horizons(horizons: object, *, source: Path | str) -> dict[str, int]:
    """Validate one complete adaptive-horizon map and return a copy.

    The map is shared by shot protocols.  Keeping validation here means a new
    protocol can override only the task entries it intentionally changes while
    still failing early when a task is missing or an invalid horizon is added.
    """
    if (
        not isinstance(horizons, dict)
        or set(horizons) != set(task_names())
        or any(type(value) is not int or not 1 <= value <= 64 for value in horizons.values())
    ):
        raise ValueError(
            f"adaptive horizon map must cover every configured task with values in [1,64]: {source}"
        )
    return {str(task): int(value) for task, value in horizons.items()}


def load_adaptive_horizons(path: Path | str | None = None) -> dict[str, int]:
    """Load the repository-wide adaptive horizon map.

    Protocol files share ``adaptive_horizons.json`` by default.  A
    profile may point at another complete map when reproducing a separately
    versioned experiment; profile-level overrides are applied by
    :func:`load_profile` after this function returns.
    """
    source = icl_preset_path(path) if path is not None else ICL_PRESETS / "adaptive_horizons.json"
    value = load_mapping(source)
    horizons = value.get("task_horizons") if "task_horizons" in value else value
    return _validate_task_horizons(horizons, source=source)


def load_profile(path: Path | str) -> dict:
    profile_path = icl_preset_path(path)
    profile = load_mapping(profile_path)
    if not isinstance(profile.get("id"), str) or not profile["id"].strip():
        raise ValueError("Protocol profile requires a non-empty id")
    harness_overrides = profile.get("harness_overrides", {})
    if not isinstance(harness_overrides, dict):
        raise ValueError("Protocol harness_overrides must be an object")
    shot_count = profile.get("shot_count")
    if shot_count not in (0, 1, None):
        raise ValueError("Published protocols support only shot_count 0 or 1")
    chunk_count = profile.get("train_chunk_count", 0)
    if type(chunk_count) is not int or chunk_count < 0:
        raise ValueError("train_chunk_count must be a nonnegative integer")
    if shot_count == 0 and chunk_count != 0:
        raise ValueError("0-shot protocols cannot contain TRAIN chunks")
    if shot_count == 1 and chunk_count < 1:
        raise ValueError("1-shot protocols must declare train_chunk_count")
    # Keep the in-memory profile contract while sharing the task map between profiles.
    profile["task_horizons"] = _load_profile_horizons(profile, profile_path)
    anchors = harness_overrides.get("live_anchor_count")
    if type(anchors) is not int or anchors < 1:
        raise ValueError("Protocol must declare a positive live_anchor_count")
    return profile


def _load_profile_horizons(profile: dict, profile_path: Path) -> dict[str, int]:
    if "task_horizons" in profile:
        raise ValueError(
            "Protocol action horizons belong in adaptive_horizon_file or adaptive_horizon_overrides"
        )
    horizon_file = profile.get("adaptive_horizon_file")
    if horizon_file is None:
        horizons = load_adaptive_horizons()
    else:
        if not isinstance(horizon_file, str) or not horizon_file.strip():
            raise ValueError("adaptive_horizon_file must be a non-empty path")
        horizon_path = Path(horizon_file)
        if not horizon_path.is_absolute():
            horizon_path = profile_path.parent / horizon_path
        horizons = load_adaptive_horizons(horizon_path)
    horizon_overrides = profile.get("adaptive_horizon_overrides", {})
    if not isinstance(horizon_overrides, dict):
        raise ValueError("adaptive_horizon_overrides must be an object")
    unknown = set(horizon_overrides) - set(task_names())
    if unknown:
        raise ValueError(f"Unknown adaptive horizon override task(s): {sorted(unknown)}")
    if any(type(value) is not int or not 1 <= value <= 64 for value in horizon_overrides.values()):
        raise ValueError("adaptive horizon overrides must be integers in [1,64]")
    horizons.update(horizon_overrides)
    return horizons
