# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
from collections.abc import Mapping
from numbers import Real

import numpy as np

from robouse_rsi.utils.geometry import _quat_mul


def validate_actions(raw, max_chunk=32, state=None):
    if not isinstance(raw, list) or not 1 <= len(raw) <= max_chunk:
        raise ValueError(f"actions must contain 1..{max_chunk} control steps")
    result = []
    ee_targets = {
        side: np.asarray((state or {}).get(f"{side}_ee_pose", []), dtype=np.float64).copy()
        for side in ("left", "right")
    }
    for item in raw:
        if not isinstance(item, Mapping):
            raise ValueError("Each action must be a command object")
        if item.get("mode") not in ("joint", "ee", "ee_delta"):
            raise ValueError("mode must be joint, ee or ee_delta")
        mode = item["mode"]
        size = 7 if mode == "ee" else 6
        packed = {}
        for side in ("left", "right"):
            vector = item.get(side)
            if (
                not isinstance(vector, (list, tuple, np.ndarray))
                or isinstance(vector, np.ndarray)
                and vector.ndim != 1
            ) or any(isinstance(v, (bool, np.bool_)) or not isinstance(v, Real) for v in vector):
                raise ValueError(f"{side} requires numeric coordinates")
            values = np.asarray(vector, dtype=np.float32)
            grip = item.get(f"{side}_gripper")
            if values.shape != (size,) or not np.isfinite(values).all():
                raise ValueError(f"{side} requires {size} finite numbers for {mode}")
            if (
                isinstance(grip, bool)
                or not isinstance(grip, (int, float))
                or not np.isfinite(grip)
                or not 0 <= grip <= 1
            ):
                raise ValueError("gripper commands must be finite values in [0,1]")
            if mode == "ee_delta":
                previous = ee_targets[side]
                if previous.shape != (7,) or not np.isfinite(previous).all():
                    raise ValueError(
                        "ee_delta requires an observed EE pose; do not mix joint then delta in one chunk"
                    )
                angle = float(np.linalg.norm(values[3:]))
                dq = np.r_[
                    np.cos(angle / 2),
                    values[3:] * (np.sin(angle / 2) / angle if angle > 1e-10 else 0.5),
                ]
                # World-frame incremental rotation multiplies on the left.
                values = np.r_[previous[:3] + values[:3], _quat_mul(dq, previous[3:])].astype(
                    np.float32
                )
            if mode in ("ee", "ee_delta"):
                norm = float(np.linalg.norm(values[3:]))
                if norm < 1e-6 or abs(norm - 1) > 0.05:
                    raise ValueError("EE quaternion must be unit length, ordered w,x,y,z")
                values[3:] /= norm
                ee_targets[side] = values.copy()
            else:
                ee_targets[side] = np.array([])
            key = f"{side}_arm_joint_state" if mode == "joint" else f"{side}_ee_pose"
            packed[key] = values
            packed[f"{side}_ee_joint_state"] = np.asarray([grip], dtype=np.float32)
        result.append(packed)
    return result


def convert_action_tensor(rows, state, config):
    # Booleans are not numeric robot actions, even though numpy can cast them.
    if config.fixed_predict_horizon and (
        not isinstance(rows, list) or len(rows) != config.predict_horizon
    ):
        raise ValueError(
            f"actions must contain exactly {config.predict_horizon} control steps; no padding or truncation"
        )
    if not isinstance(rows, list) or not 1 <= len(rows) <= config.predict_horizon:
        raise ValueError("Invalid prediction horizon")
    if any(
        not isinstance(r, list) or len(r) != 14 or any(type(v) not in (int, float) for v in r)
        for r in rows
    ):
        raise ValueError("actions must have shape [T,14] with numeric values")
    tensor = np.asarray(rows, dtype=np.float64)
    if not np.isfinite(tensor).all():
        raise ValueError("Nonfinite actions")
    raw = []
    prior_joint = {
        arm: np.asarray(state.get(f"{arm}_arm_joint_state", [])) for arm in ("left", "right")
    }
    for index, row in enumerate(tensor):
        item = {
            "mode": config.action_space,
            "left": row[:6],
            "left_gripper": float(row[6]),
            "right": row[7:13],
            "right_gripper": float(row[13]),
        }
        for arm in ("left", "right"):
            vector = item[arm]
            if config.action_space == "ee_delta":
                translation, rotation = (
                    float(np.linalg.norm(vector[:3])),
                    float(np.linalg.norm(vector[3:])),
                )
                if (
                    translation > config.max_translation_m + 1e-6
                    or rotation > config.max_rotation_rad + 1e-6
                ):
                    raise ValueError(
                        f"actions[{index}].{arm}: translation L2={translation:.8f}m "
                        f"(limit {config.max_translation_m}m), rotation L2={rotation:.8f}rad "
                        f"(limit {config.max_rotation_rad}rad); bounds are norms, not per-axis limits"
                    )
            else:
                if (
                    prior_joint[arm].shape != (6,)
                    or np.max(np.abs(vector - prior_joint[arm]))
                    > config.max_joint_increment_rad + 1e-6
                ):
                    raise ValueError("Absolute joint target change exceeds bound")
                prior_joint[arm] = vector
        raw.append(item)
    return validate_actions(raw, config.predict_horizon, state)
