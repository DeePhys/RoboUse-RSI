"""The upstream RGB-only observation and native joint-action contracts."""

import numpy as np

from robouse_rsi.core.execution import EXECUTION_STATUS_KEY

CAMERAS = ("cam_head", "cam_left_wrist", "cam_right_wrist")
STATE = {
    f"{arm}_{key}": size
    for arm in ("left", "right")
    for key, size in (
        ("arm_joint_state", 6),
        ("ee_joint_state", 1),
        ("ee_pose", 7),
    )
}
ACTION = {key: size for key, size in STATE.items() if not key.endswith("ee_pose")}


def _vector(value, size, name):
    array = np.asarray(value, dtype=float)
    if array.shape != (size,) or not np.isfinite(array).all():
        raise ValueError(f"{name} requires {size} finite values")
    return array.tolist()


def public_observation(raw, status):
    instruction = raw.get("instruction")
    if not isinstance(instruction, str) or not instruction.strip():
        raise ValueError("RoboDojo must supply a task instruction")
    state = {key: _vector(raw["state"][key], size, key) for key, size in STATE.items()}
    vision = {}
    for camera in CAMERAS:
        image = np.asarray(raw["vision"][camera]["color"])
        if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] not in (3, 4):
            raise ValueError(f"{camera} requires a uint8 RGB image")
        vision[camera] = {"color": np.ascontiguousarray(image[..., :3])}
    # Neither arbitrary additional_info nor image_state from the simulator is
    # forwarded. Upstream Bridge derives image_state from these public poses.
    return {
        "instruction": instruction,
        "state": state,
        "vision": vision,
        "additional_info": {EXECUTION_STATUS_KEY: dict(status)},
    }


def joint_action(action):
    if not isinstance(action, dict) or set(action) != set(ACTION):
        raise ValueError("Expected joint targets for both X5 arms and grippers")
    return {key: _vector(action[key], size, key) for key, size in ACTION.items()}
