from collections.abc import Mapping
from typing import Any

import numpy as np

from robouse_rsi.integrations.benchmarks.observations.robotwin import encode_obs


def build_policy_request(observation: Mapping[str, Any], instruction: str, reset: bool) -> dict:
    """Build a pi0.5 WebSocket request with head, right and left RGB frames, a float32
    14-element state, the instruction and an episode reset flag.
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
