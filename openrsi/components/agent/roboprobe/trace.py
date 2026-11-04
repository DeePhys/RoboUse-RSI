# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Structured trace helpers for RoboDojo L3 Inspect episodes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

_CAMERA_NAMES = {
    "cam_head": "head",
    "cam_left_wrist": "left_wrist",
    "cam_right_wrist": "right_wrist",
}


def video_frame_counts(task_env: Any, env_idx: int = 0) -> dict[str, int]:
    """Read encoded frame counts without causing a new observation."""
    writers_by_env = getattr(task_env, "video_writers", {})
    writers = writers_by_env.get(env_idx, {}) if isinstance(writers_by_env, Mapping) else {}
    return {
        _CAMERA_NAMES.get(str(camera), str(camera).removeprefix("cam_")): int(writer.n_frames)
        for camera, writer in writers.items()
        if hasattr(writer, "n_frames")
    }


def env_step(task_env: Any, env_idx: int = 0) -> int | None:
    """Read RoboDojo's executed-action counter for one environment."""
    counts = getattr(task_env, "take_action_cnt", None)
    if counts is None:
        return None
    try:
        if isinstance(counts, (list, tuple, np.ndarray)):
            return int(np.asarray(counts)[env_idx])
        return int(counts)
    except (IndexError, TypeError, ValueError):
        return None


def frame_ranges(
    frame_start: Mapping[str, int],
    frame_end: Mapping[str, int],
    *,
    include_frame: bool = False,
) -> dict[str, dict[str, int | None]]:
    """Build half-open per-camera ranges from two writer snapshots."""
    ranges: dict[str, dict[str, int | None]] = {}
    for camera in sorted(set(frame_start) | set(frame_end)):
        start = int(frame_start.get(camera, 0))
        end = max(start, int(frame_end.get(camera, start)))
        bounds: dict[str, int | None] = {"start": start, "end": end}
        if include_frame:
            bounds["frame"] = end - 1 if end > start else None
        ranges[camera] = bounds
    return ranges


def named_state(labels: tuple[str, ...], state: Mapping[str, Any]) -> dict[str, float]:
    """Serialize the measured joint state in model-facing label order."""
    values: list[float] = []
    for channel, size in (
        ("left_arm_joint_state", 6),
        ("left_ee_joint_state", 1),
        ("right_arm_joint_state", 6),
        ("right_ee_joint_state", 1),
    ):
        channel_values = np.asarray(state.get(channel, np.zeros(size))).reshape(-1)
        if channel_values.size < size:
            channel_values = np.pad(channel_values, (0, size - channel_values.size))
        values.extend(float(value) for value in channel_values[:size])
    return dict(zip(labels, values, strict=True))


def measured_flange_poses(state: Mapping[str, Any]) -> dict[str, list[float]]:
    """Record the world-frame flange poses a Cartesian rollout was driven from.

    Without these the trace cannot say where either hand actually was, which
    leaves a Cartesian episode un-auditable from the log alone.
    """
    poses: dict[str, list[float]] = {}
    for arm in ("left", "right"):
        raw = np.asarray(state.get(f"{arm}_ee_pose", []), dtype=np.float64).reshape(-1)
        if raw.size < 7 or not np.isfinite(raw[:7]).all():
            continue
        poses[f"{arm}_ee_pose"] = [float(value) for value in raw[:7]]
    return poses
