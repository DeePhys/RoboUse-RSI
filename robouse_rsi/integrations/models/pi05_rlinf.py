# Configuration and observation contract adapted from RPent (Apache-2.0),
# revision 0e406bb96d670d0c18a4cea9a6ea047119661d19.
"""Reference RLinf/OpenPI inference, exposed through the RoboUse-RSI policy lifecycle."""

import json
import os
import shutil
from pathlib import Path

import numpy as np

from robouse_rsi.integrations.models.policy import BasePolicy


def encode_observation(observation, layout="grouped"):
    parts = []
    for key, size in (
        ("left_arm_joint_state", 6),
        ("right_arm_joint_state", 6),
        ("left_ee_joint_state", 1),
        ("right_ee_joint_state", 1),
    ):
        part = np.asarray(observation["state"][key], dtype=np.float32)
        if part.shape != (size,) or not np.isfinite(part).all():
            raise ValueError(f"Invalid measured robot state: {key}")
        parts.append(part)
    state = np.concatenate(parts)
    if layout == "interleaved":
        state = state[list(range(6)) + [12] + list(range(6, 12)) + [13]]
    elif layout != "grouped":
        raise ValueError("Unknown checkpoint state layout")
    result = {
        "states": state[None],
        "task_descriptions": [str(observation.get("instruction") or "")],
    }
    for key, camera in (
        ("main_images", "cam_head"),
        ("wrist_images", "cam_left_wrist"),
        ("extra_view_images", "cam_right_wrist"),
    ):
        frame = np.asarray(observation["vision"][camera]["color"])
        if frame.ndim != 3 or frame.shape[-1] != 3 or frame.dtype != np.uint8:
            raise ValueError(f"Expected uint8 RGB camera {camera}")
        result[key] = frame[None]
    return result


def decode_actions(value, layout="grouped"):
    value = np.asarray(value, dtype=np.float32)
    if value.ndim == 3 and value.shape[0] == 1:
        value = value[0]
    if value.ndim != 2 or value.shape[-1] != 14 or not np.isfinite(value).all():
        raise ValueError("RLinf RoboDojo policy must return finite [T,14] actions")
    if layout == "interleaved":
        value = value[:, list(range(6)) + list(range(7, 13)) + [6, 13]]
    elif layout != "grouped":
        raise ValueError("Unknown checkpoint action layout")
    return [
        {
            "left_arm_joint_state": row[:6],
            "right_arm_joint_state": row[6:12],
            "left_ee_joint_state": row[12:13],
            "right_ee_joint_state": row[13:14],
        }
        for row in value
    ]


class Model(BasePolicy):
    config_file = "pi05_robodojo.json"

    def __init__(self, settings):
        import torch
        from omegaconf import OmegaConf
        from rlinf.models.embodiment.openpi import get_model

        if set(settings) - {"weights", "device", "seed", "tokenizer", "checkpoint_layout"}:
            raise ValueError("Unknown RLinf policy settings")
        root = Path(settings["weights"]).expanduser().resolve()
        if not (root / "model.safetensors").is_file():
            raise FileNotFoundError(root / "model.safetensors")
        config_path = Path(__file__).resolve().parents[2] / "config/references" / self.config_file
        if settings.get("tokenizer"):
            tokenizer = Path(settings["tokenizer"]).expanduser().resolve()
            cache = root / "openpi-cache"
            target = cache / "big_vision/paligemma_tokenizer.model"
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and target.read_bytes() != tokenizer.read_bytes():
                raise ValueError("Tokenizer cache differs from the configured asset")
            if not target.exists():
                shutil.copyfile(tokenizer, target)
            os.environ["OPENPI_DATA_HOME"] = str(cache)
        config = json.loads(config_path.read_text())
        config["model_path"] = str(root)
        torch.manual_seed(int(settings.get("seed", 0)))
        self.checkpoint_layout = settings.get("checkpoint_layout", "grouped")
        if self.checkpoint_layout not in ("grouped", "interleaved"):
            raise ValueError("checkpoint_layout must be grouped or interleaved")
        self.model = get_model(OmegaConf.create(config), torch_dtype=None)
        if self.checkpoint_layout == "interleaved":
            from dataclasses import replace

            from openpi import transforms
            from rlinf.models.embodiment.openpi.transforms.pipeline import build_openpi_transforms

            before, after = build_openpi_transforms(str(root), config["openpi"]["config_name"])
            mask = transforms.make_bool_mask(6, -1, 6, -1)

            def adjust(items):
                return [
                    replace(item, mask=mask)
                    if isinstance(item, (transforms.DeltaActions, transforms.AbsoluteActions))
                    else item
                    for item in items
                ]

            self.model.setup_transforms(adjust(before), adjust(after))
        self.model.to(settings.get("device", "cuda")).eval()
        self.reset()

    def update_obs(self, observation):
        self._observation = encode_observation(observation, self.checkpoint_layout)

    def get_action(self):
        import torch

        if self._observation is None:
            raise RuntimeError("update_obs must precede prediction")
        with torch.no_grad():
            actions, _ = self.model.predict_action_batch(self._observation, mode="eval")
        if hasattr(actions, "detach"):
            actions = actions.detach().cpu().numpy()
        return decode_actions(actions, self.checkpoint_layout)

    def close(self):
        self.model = None
        self.reset()
