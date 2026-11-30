"""Reference LIBERO Pi0.5 model, using the same isolated policy service lifecycle."""

import os

import numpy as np

from robouse_rsi.integrations.models.pi05_rlinf import Model as RLinfModel


def encode_observation(obs):
    state = np.asarray(obs["states"], dtype=np.float32)
    if state.shape != (8,) or not np.isfinite(state).all():
        raise ValueError("LIBERO requires finite [8] proprioception")
    result = {
        "states": state[None],
        "task_descriptions": [str(obs["task_descriptions"])],
        "extra_view_images": None,
    }
    for key in ("main_images", "wrist_images"):
        value = np.asarray(obs[key])
        if value.ndim != 3 or value.shape[-1] != 3 or value.dtype != np.uint8:
            raise ValueError("Expected uint8 RGB")
        result[key] = value[None]
    return result


def decode_actions(value):
    a = np.asarray(value, dtype=np.float32)
    if a.ndim == 3 and a.shape[0] == 1:
        a = a[0]
    if a.ndim != 2 or a.shape[-1] != 7 or not np.isfinite(a).all():
        raise ValueError("Expected finite [T,7] OSC actions")
    return [{"value": row.tolist()} for row in a]


class Model(RLinfModel):
    config_file = "pi05_libero.json"

    def __init__(self, settings):
        if "checkpoint_layout" in settings:
            raise ValueError("LIBERO has its own 8D state and 7D action layout")
        os.environ["ROBOT_PLATFORM"] = "LIBERO"
        super().__init__(settings)

    def update_obs(self, observation):
        self._observation = encode_observation(observation)

    def get_action(self):
        import torch

        if self._observation is None:
            raise RuntimeError("update_obs must precede inference")
        with torch.no_grad():
            value, _ = self.model.predict_action_batch(self._observation, mode="eval")
        if hasattr(value, "detach"):
            value = value.detach().cpu().numpy()
        return decode_actions(value)
