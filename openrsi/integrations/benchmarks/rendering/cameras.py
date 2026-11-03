"""Native RoboCasa offscreen camera capture."""

from typing import Any

import numpy as np

CAMERA_ROBOSUITE_NAMES = {
    "primary": "robot0_agentview_left",
    "secondary": "robot0_agentview_right",
    "wrist": "robot0_eye_in_hand",
}


def render_camera_512(
    env: Any, *, flip_images: bool = True, size: int = 512
) -> dict[str, np.ndarray]:
    """Independent high-res offscreen render, decoupled from the env's
    configured 224x224 observation cameras -- ``env.sim.render`` is a
    direct low-level mujoco/robosuite call that accepts any width/height
    regardless of how the observation cameras were set up at env creation."""
    frames: dict[str, np.ndarray] = {}
    for camera_key, robosuite_name in CAMERA_ROBOSUITE_NAMES.items():
        raw = env.sim.render(camera_name=robosuite_name, width=size, height=size, depth=False)
        frame = np.asarray(raw, dtype=np.uint8)
        if flip_images:
            frame = np.flipud(frame)
        frames[camera_key] = np.ascontiguousarray(frame)
    return frames
