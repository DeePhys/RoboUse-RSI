# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Translate RoboDojo public sensors and live embodiment limits for RoboProbe."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import numpy as np
import yaml

from openrsi.components.agent.motion_planning.embodiment_docs import (
    ARX_X5_JOINT_DOCS,
    build_arx_x5_docs,
)
from openrsi.components.agent.motion_planning.trace import env_step
from openrsi.config.robots.robodojo_x5 import JOINT_CHANNELS
from openrsi.core.motion import ActionSpec, InfrastructureFailure, Observation
from openrsi.utils.image.dataset import decode_image_bit

_GRIPPER_EPS_PATTERN = "gripper_eps="
_TRACKED_ARM_STEP_RAD = 0.05
_TRACKED_GRIPPER_STEP = 0.25


def _robodojo_root() -> Path:
    raw = os.environ.get("ROBODOJO_ROOT")
    if raw:
        return Path(raw)
    raise InfrastructureFailure(
        "ROBODOJO_ROOT is unset; point it at the RoboDojo checkout so the "
        "adapter can read the embodiment limits."
    )


def _as_numpy(value: Any) -> np.ndarray:
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.asarray(value, dtype=np.float64)


def _gripper_eps(root: Path) -> float:
    text = (root / "env/robot_manager/control_manager.py").read_text(encoding="utf-8")
    for token in text.split():
        if token.startswith(_GRIPPER_EPS_PATTERN):
            return float(token.split("=", 1)[1].rstrip(",)"))
    raise RuntimeError("RoboDojo MetaControl gripper_eps was not found")


def _declared_step(span: float, per_step: float) -> float | None:
    """The per-step budget to declare for one arm joint, in radians.

    ``per_step`` is the actuator ceiling; what gets declared is the smaller of
    that and what the controller demonstrably tracks.
    """
    if not np.isfinite(per_step) or per_step <= 0:
        return None
    per_step = min(per_step, _TRACKED_ARM_STEP_RAD)
    if per_step >= span:
        return None
    return float(per_step)


def _gripper_step(span: float, per_step: float) -> float | None:
    if not np.isfinite(per_step) or per_step <= 0:
        return None
    return float(min(span, per_step, _TRACKED_GRIPPER_STEP))


def _arm_velocity_limit_sim(root: Path) -> float:
    text = (root / "env/robot_manager/robot_config/x5.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if "velocity_limit_sim" in line:
            return float(line.split("=", 1)[1].strip().rstrip(","))
    raise RuntimeError("RoboDojo X5 velocity_limit_sim was not found")


def _positive_rate(name: str, value: float) -> float:
    if not np.isfinite(value) or value <= 0:
        raise InfrastructureFailure(
            f"RoboDojo reported {name}={value!r}; it must be finite and > 0. "
            "Check the observation section of the RoboDojo env config."
        )
    return float(value)


def _is_decoded_rgb_image(color: Any) -> bool:
    return isinstance(color, np.ndarray) and color.ndim >= 3


def _camera_color_rgb(color: Any) -> np.ndarray:
    if _is_decoded_rgb_image(color):
        return color
    if os.environ.get("EVAL_ENV_TYPE") == "debug":
        return np.asarray(decode_image_bit(color))
    return np.asarray(color)


def _observation(task_env: Any, policy_step: int) -> Observation:
    raw = task_env.get_obs()
    camera_views = raw.get("vision") or {}
    images = {
        name: _camera_color_rgb(view["color"])
        for name, view in camera_views.items()
        if isinstance(view, dict) and "color" in view
    }
    extra: dict[str, Any] = {}
    for key in ("additional_info", "data_format_version", "env_idx"):
        if key in raw:
            extra[key] = raw[key]
    env_idx = raw.get("env_idx", 0)
    env_seeds = getattr(task_env, "env_seeds", None)
    if isinstance(env_idx, int) and env_seeds is not None:
        try:
            layout_id = env_seeds[env_idx]
        except (IndexError, KeyError, TypeError):
            layout_id = None
        if layout_id is not None:
            extra["layout_id"] = int(layout_id)
    task_name = getattr(task_env, "task_name", None)
    if isinstance(task_name, str) and task_name.strip():
        extra["task"] = task_name.strip()
    current_env_step = env_step(task_env)
    if current_env_step is not None:
        extra["env_step"] = current_env_step
    return Observation(
        images=images,
        robot_state=raw.get("state") or {},
        instruction=(
            raw.get("instruction")
            or raw.get("instructions")
            or getattr(task_env, "instruction", None)
        ),
        step=current_env_step or 0,
        episode_step_limit=getattr(task_env, "step_lim", None),
        metadata=extra,
    )


def _remaining_env_steps(task_env: Any) -> int | None:
    """Env steps left before RoboDojo ends the episode.

    This, not the LLM call budget, is what actually runs out: it is the
    ``take_action_cnt >= step_lim`` arm of RoboDojo's ``is_episode_end``. The
    model is told the number so it can spend steps where they matter, coarsely
    while approaching and finely on contact.
    """
    limit = getattr(task_env, "step_lim", None)
    used = env_step(task_env)
    if used is None:
        return None
    try:
        return max(0, int(limit) - used)
    except (TypeError, ValueError):
        return None


def _action_spec(task_env: Any) -> ActionSpec:
    """Read bounds and control rate from the live RoboDojo embodiment."""
    action_type = os.environ.get("L3_INSPECT_ACTION_TYPE", "joint")
    if action_type != "joint":
        raise InfrastructureFailure(
            f"L3_INSPECT_ACTION_TYPE={action_type!r} is unsupported; set it to "
            "'joint' or unset it. RoboDojo's EE action is quaternion+IK, and "
            "this adapter rejects quaternion pose spaces as unsafe for "
            "per-dimension interpolation."
        )
    manager = getattr(task_env, "robot_manager", None)
    if manager is None:
        if os.environ.get("EVAL_ENV_TYPE") != "debug":
            raise RuntimeError("RoboDojo robot_manager is required to derive action bounds")
        return _debug_action_spec()

    labels: list[str] = []
    low: list[float] = []
    high: list[float] = []
    max_step: list[float | None] = []
    sides: list[str] = []
    mount_poses: dict[str, Any] = {}
    control_hz = _positive_rate(
        "collect_freq",
        float(getattr(task_env.obs_manager, "collect_freq", 0.0)),
    )
    collect_interval = _positive_rate(
        "collect_interval",
        float(getattr(task_env.obs_manager, "collect_interval", 0.0)),
    )
    gripper_step = _gripper_step(1.0, _gripper_eps(_robodojo_root()) * collect_interval)
    for index, robot in enumerate(manager.robot_list):
        if robot.type != "target":
            continue
        side = str(robot.arm_name).removesuffix("_arm")
        sides.append(side)
        mount_pose = getattr(robot, "entity_origin_pose", None)
        if mount_pose is not None:
            mount_poses[side] = mount_pose
        asset = manager.robot_key[index]
        limits = _as_numpy(asset.data.soft_joint_pos_limits[0, robot.arm_joint_indices])
        names = tuple(str(name) for name in robot.arm_joints_name)
        if limits.shape != (len(names), 2):
            raise RuntimeError(
                f"{side} joint limits have shape {limits.shape}, expected {(len(names), 2)}"
            )
        velocities = _as_numpy(asset.data.joint_vel_limits[0, robot.arm_joint_indices])
        if velocities.shape != (len(names),):
            raise RuntimeError(
                f"{side} joint velocity limits have shape {velocities.shape}, "
                f"expected {(len(names),)}"
            )
        labels.extend(f"{side}_{name}" for name in names)
        low.extend(float(value) for value in limits[:, 0])
        high.extend(float(value) for value in limits[:, 1])
        max_step.extend(
            _declared_step(float(hi - lo), float(vel) / control_hz)
            for lo, hi, vel in zip(limits[:, 0], limits[:, 1], velocities, strict=True)
        )
        labels.append(f"{side}_gripper")
        low.append(0.0)
        high.append(1.0)
        max_step.append(gripper_step)

    spec = ActionSpec(
        channels=JOINT_CHANNELS,
        labels=tuple(labels),
        low=np.asarray(low, dtype=np.float64),
        high=np.asarray(high, dtype=np.float64),
        control_hz=control_hz,
        docs=build_arx_x5_docs(mount_poses),
        max_step=tuple(max_step),
    )
    if tuple(sides) != ("left", "right") or len(spec.labels) != 14:
        raise RuntimeError(
            "RoboDojo_Agent_L3_Inspect expected a dual 6-DoF ARX X5 enumerated left "
            f"then right, matching the joint channel order, got sides={sides}, "
            f"dimensions={len(spec.labels)}"
        )
    return spec


def _debug_action_spec() -> ActionSpec:
    root_value = os.environ.get("ROBODOJO_ROOT")
    if not root_value:
        raise InfrastructureFailure(
            "ROBODOJO_ROOT is unset; L3 inspect debug evaluation reads the joint "
            "limits from the RoboDojo checkout."
        )
    root = Path(root_value)
    urdf = ElementTree.parse(root / "Assets/Robots/x5/X5A.urdf")
    arm_joints = []
    for joint in urdf.getroot().findall("joint"):
        name = joint.get("name", "")
        if name not in {f"joint{i}" for i in range(1, 7)}:
            continue
        limit = joint.find("limit")
        if limit is None:
            raise RuntimeError(f"URDF joint {name} has no limit")
        arm_joints.append((name, float(limit.get("lower", "")), float(limit.get("upper", ""))))
    arm_joints.sort(key=lambda item: int(item[0].removeprefix("joint")))
    if len(arm_joints) != 6:
        raise RuntimeError(f"expected six X5 arm joints in URDF, got {arm_joints}")
    env_config = yaml.safe_load((root / "env_cfg/arx_x5.yml").read_text(encoding="utf-8"))
    sim_config = yaml.safe_load((root / "env_cfg/sim/sim_config.yml").read_text(encoding="utf-8"))
    control_hz = _positive_rate("collect_freq", float(env_config["observation"]["collect_freq"]))
    collect_interval = _positive_rate(
        "collect_interval", 1.0 / (float(sim_config["dt"]) * control_hz)
    )
    arm_velocity = _arm_velocity_limit_sim(root)
    gripper_step = _gripper_step(1.0, _gripper_eps(root) * collect_interval)
    labels: list[str] = []
    low: list[float] = []
    high: list[float] = []
    max_step: list[float | None] = []
    for side in ("left", "right"):
        for name, lower, upper in arm_joints:
            labels.append(f"{side}_{name}")
            low.append(lower)
            high.append(upper)
            max_step.append(_declared_step(upper - lower, arm_velocity / control_hz))
        labels.append(f"{side}_gripper")
        low.append(0.0)
        high.append(1.0)
        max_step.append(gripper_step)
    return ActionSpec(
        channels=JOINT_CHANNELS,
        labels=tuple(labels),
        low=np.asarray(low, dtype=np.float64),
        high=np.asarray(high, dtype=np.float64),
        control_hz=control_hz,
        docs=ARX_X5_JOINT_DOCS,
        max_step=tuple(max_step),
    )
