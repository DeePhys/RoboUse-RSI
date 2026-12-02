"""Local FlashVLA-exported Pi0.5 baseline behind the common policy lifecycle.

Only the third-party neural network and its checkpoint processors are imported.
Legacy weights are converted in memory using the official converter, then loaded
strictly; downloaded files remain unchanged. No streaming/FlashVLA policy is used.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from robouse_rsi.integrations.models.pi05_openpi import encode_obs
from robouse_rsi.integrations.models.policy import BasePolicy
from robouse_rsi.integrations.models.state import get_robot_action_dim_info, unpack_robot_state


class Model(BasePolicy):
    def __init__(self, settings):
        import torch

        # Import for registry side effects before loading checkpoint processors.
        from flashvla.policies.pi05 import processor  # noqa: F401
        from flashvla.policies.pi05.configuration_pi05 import PI05Config
        from flashvla.policies.pi05.convert_legacy_checkpoint import convert_legacy_state_dict
        from flashvla.policies.pi05.modeling_pi05 import PI05Policy
        from lerobot.configs.types import FeatureType, NormalizationMode, PolicyFeature
        from lerobot.processor import PolicyProcessorPipeline
        from lerobot.processor.converters import (
            batch_to_transition,
            policy_action_to_transition,
            transition_to_batch,
            transition_to_policy_action,
        )
        from safetensors.torch import load_file

        root = Path(settings["weights"]).expanduser().resolve()
        tokenizer = Path(settings["tokenizer"]).expanduser().resolve()
        if (
            not (root / "model.safetensors").is_file()
            or not (tokenizer / "tokenizer.json").is_file()
        ):
            raise FileNotFoundError("Local checkpoint and tokenizer are required")
        raw = json.loads((root / "config.json").read_text())
        if raw.pop("type") != "pi05":
            raise ValueError("This adapter requires a baseline pi05 checkpoint")
        for name in ("vlm_config", "action_expert_config"):
            if raw.pop(name, {}) != {}:
                raise ValueError(f"Non-default backbone definition: {name}")
        for name in ("input_features", "output_features"):
            raw[name] = {
                k: PolicyFeature(FeatureType(v["type"]), tuple(v["shape"]))
                for k, v in raw[name].items()
            }
        raw["normalization_mapping"] = {
            k: NormalizationMode(v) for k, v in raw["normalization_mapping"].items()
        }
        raw.update(device="cpu", compile_model=False, fuse_qkv=False, fuse_gate_up=False)
        cfg = PI05Config(**raw)
        self.horizon = int(settings.get("horizon", cfg.n_action_steps))
        if not 1 <= self.horizon <= cfg.chunk_size:
            raise ValueError("Invalid execution horizon")
        torch.manual_seed(int(settings.get("seed", 0)))
        self.policy = PI05Policy(cfg)
        weights = load_file(str(root / "model.safetensors"))
        weights = convert_legacy_state_dict(weights, tied_heads=False)
        self.policy.load_state_dict(weights, strict=True)
        del weights
        self.device = settings.get("device", "cuda")
        self.policy.to(self.device).eval()
        cfg.device = self.device
        self.pre = PolicyProcessorPipeline.from_pretrained(
            str(root),
            config_filename="policy_preprocessor.json",
            overrides={
                "device_processor": {"device": self.device},
                "tokenizer_processor": {"tokenizer_name": str(tokenizer)},
            },
            to_transition=batch_to_transition,
            to_output=transition_to_batch,
        )
        self.post = PolicyProcessorPipeline.from_pretrained(
            str(root),
            config_filename="policy_postprocessor.json",
            to_transition=policy_action_to_transition,
            to_output=transition_to_policy_action,
        )
        self.dimensions = get_robot_action_dim_info(settings.get("env_cfg_type", "arx_x5"))
        if (
            cfg.output_features["action"].shape != (14,)
            or sum(self.dimensions["arm_dim"] + self.dimensions["ee_dim"]) != 14
        ):
            raise ValueError("Checkpoint must match the 14D joint/gripper robot layout")
        self.reset()
        print(
            "Pi0.5 baseline loaded strictly; joint action order: left arm, left gripper, right arm, right gripper",
            flush=True,
        )

    def reset(self):
        self._observation = None
        self.policy.reset()

    def update_obs(self, obs):
        # Native RoboDojo cameras + measured joints, using the same ordering as
        # the public RoboDojo LeRobot data converter.
        self._observation = encode_obs(obs, "joint", self.dimensions)

    def get_action(self):
        import torch

        if self._observation is None:
            raise RuntimeError("update_obs must precede inference")
        obs = self._observation
        batch = {"observation.state": torch.from_numpy(obs["state"].copy()), "task": obs["prompt"]}
        for name, frame in obs["images"].items():
            batch["observation.images." + name] = torch.from_numpy(frame.copy()).float() / 255.0
        with torch.inference_mode():
            result = self.policy.predict_action_chunk(self.pre(batch))
            result = self.post(result)[0, : self.horizon].float().cpu().numpy()
        if result.shape != (self.horizon, 14) or not np.isfinite(result).all():
            raise ValueError("Invalid Pi0.5 action chunk")
        # Quantile unnormalization can overshoot the actuator range slightly.
        result[:, [6, 13]] = np.clip(result[:, [6, 13]], 0.0, 1.0)
        return unpack_robot_state(result, "joint", self.dimensions)

    def close(self):
        self._observation = None
