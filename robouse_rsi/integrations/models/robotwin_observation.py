"""RoboTwin observation to the Pi0.5 policy request protocol."""

from collections.abc import Mapping
from typing import Any

import numpy as np

from robouse_rsi.integrations.benchmarks.observations.robotwin import encode_obs


def build_policy_request(observation: Mapping[str, Any], instruction: str, reset: bool) -> dict:
    """The websocket request of the pi0.5 policy protocol for this project.

    ``{"input_rgb_arr": [head, right, left] uint8 HxWx3, "input_state":
    float32[14], "instruction": str, "reset": bool}``. The server applies what
    ``PI0.update_observation_window`` does (HWC->CHW, the cam_high /
    cam_left_wrist / cam_right_wrist mapping, prompt), so we send exactly what
    ``encode_obs`` returns.
    """
    input_rgb_arr, input_state = encode_obs(observation)
    return {
        "input_rgb_arr": [
            np.ascontiguousarray(np.asarray(img, dtype=np.uint8)) for img in input_rgb_arr
        ],
        "input_state": np.asarray(input_state, dtype=np.float32).reshape(-1),
        "instruction": str(instruction),
        "reset": bool(reset),
    }
