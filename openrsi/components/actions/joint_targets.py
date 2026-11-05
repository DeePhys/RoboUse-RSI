# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Validated RoboDojo joint targets and speed-limited interpolation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from openrsi.config.robots.robodojo_x5 import JOINT_CHANNELS
from openrsi.core.motion import Action, ActionSpace, MotionPlan


def _label_index(labels: Sequence[str]) -> dict[str, int]:
    return {label: index for index, label in enumerate(labels)}


def _named_targets_to_vector(
    *,
    labels: Sequence[str],
    current: np.ndarray,
    targets: Mapping[str, Any],
    low: np.ndarray,
    high: np.ndarray,
) -> tuple[np.ndarray | None, str | None, list[str]]:
    vector = current.astype(np.float64, copy=True)
    label_map = _label_index(labels)
    clamp_notes: list[str] = []
    for name, raw in targets.items():
        if name not in label_map:
            return None, f"unknown dimension {name!r}", []
        index = label_map[name]
        requested = float(raw)
        if not np.isfinite(requested):
            return None, f"target for {name!r} must be finite", []
        clamped = float(np.clip(requested, low[index], high[index]))
        if clamped != requested:
            clamp_notes.append(f"{name}: requested {requested:.4f}, clamped to {clamped:.4f}")
        vector[index] = clamped
    return vector, None, clamp_notes


def _interpolate_chunk(
    *,
    current: np.ndarray,
    target: np.ndarray,
    max_step: Sequence[float | None],
    control_hz: float,
    low: np.ndarray,
    high: np.ndarray,
) -> MotionPlan:
    action_space = ActionSpace(JOINT_CHANNELS)
    steps = max(1, _interpolation_steps(current, target, max_step))
    waypoints: list[np.ndarray] = []
    for step_index in range(steps):
        alpha = (step_index + 1) / steps
        waypoint = current + alpha * (target - current)
        waypoint = np.clip(waypoint, low, high)
        waypoints.append(waypoint)
    actions = []
    for index, waypoint in enumerate(waypoints):
        decoded = action_space.decode(waypoint.tolist())
        meta: dict[str, Any] = {}
        if index == len(waypoints) - 1:
            meta["chunk_final"] = True
        actions.append(
            Action(actuator="robot", command="joint", parameters=decoded.parameters, metadata=meta)
        )
    return MotionPlan(actions=actions, control_hz=control_hz)


def _interpolation_steps(
    current: np.ndarray, target: np.ndarray, max_step: Sequence[float | None]
) -> int:
    if np.allclose(current, target, atol=1e-9, rtol=0.0):
        return 1
    steps = 1
    for index, (start, end) in enumerate(zip(current, target, strict=True)):
        delta = abs(float(end) - float(start))
        if delta <= 1e-12:
            continue
        limit = max_step[index]
        if limit is None or limit <= 0:
            continue
        steps = max(steps, int(np.ceil(delta / float(limit))))
    return steps


def _vector_from_state(state: Mapping[str, Any]) -> np.ndarray:
    """Flatten a RoboDojo state dict in joint-channel order.

    Labels, bounds and per-step limits are all indexed by that same position, so
    nothing here may be derived from the text of a label.
    """
    return np.asarray(ActionSpace(JOINT_CHANNELS).encode(state), dtype=np.float64)


def _state_dict_from_vector(vector: Sequence[float]) -> dict[str, np.ndarray]:
    return dict(ActionSpace(JOINT_CHANNELS).decode(vector).parameters)
