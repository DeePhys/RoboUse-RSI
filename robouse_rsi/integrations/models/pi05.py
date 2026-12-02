"""LeRobot Pi0.5 adapter for RoboCasa, preserving the checkpoint's 16-D state."""

import logging
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from robouse_rsi.integrations.models.policy import BasePolicy

LOGGER = logging.getLogger(__name__)

# Cosmos protocol camera key -> RoboCasa observation key -> pi0.5's LeRobot
# feature key. Mirrors benchmark/rollouts/run_remote_robocasa_collect.py's own
# prepare_observation camera_mapping (primary=agentview_left,
# secondary=agentview_right, wrist=eye_in_hand).
CAMERA_TO_LEROBOT_KEY = {
    "primary_image": "observation.images.robot0_agentview_left_image",
    "secondary_image": "observation.images.robot0_agentview_right_image",
    "wrist_image": "observation.images.robot0_eye_in_hand_image",
}


class PI05Backend:
    """Wraps a loaded PI05Policy behind the InferenceRequest/Response contract."""

    def __init__(self, checkpoint: Path, device: str = "cuda") -> None:
        import torch
        from lerobot.policies.factory import get_policy_class, make_pre_post_processors

        self._torch = torch
        self.device = device
        self.checkpoint = Path(checkpoint)

        LOGGER.info("loading pi05 policy from %s", self.checkpoint)
        policy_cls = get_policy_class("pi05")
        self.policy = policy_cls.from_pretrained(str(self.checkpoint))
        self.policy.to(device)
        self.policy.eval()

        # The checkpoint's preprocessor.json references the tokenizer by its
        # original HF hub name (google/paligemma-3b-pt-224), which is a
        # GATED repo requiring an authenticated, access-granted HF token --
        # not available on this cluster. The checkpoint bundles its own
        # tokenizer files locally (tokenizer/tokenizer.json etc, confirmed
        # 2026-09-08), so override the tokenizer_processor step's
        # tokenizer_name to that local directory instead of re-downloading.
        self.preprocessor, self.postprocessor = make_pre_post_processors(
            self.policy.config,
            pretrained_path=str(self.checkpoint),
            preprocessor_overrides={
                "tokenizer_processor": {"tokenizer_name": str(self.checkpoint / "tokenizer")}
            },
        )

        self.chunk_size = int(self.policy.config.chunk_size)
        self.n_action_steps = int(self.policy.config.n_action_steps)
        self.action_dim = int(self.policy.config.output_features["action"].shape[0])
        self.image_size = 128  # checkpoint's own input_features image shape
        self.requests_served = 0
        self._lock = threading.Lock()  # one GPU, one forward pass at a time
        LOGGER.info(
            "pi05 ready: chunk_size=%d n_action_steps=%d action_dim=%d",
            self.chunk_size,
            self.n_action_steps,
            self.action_dim,
        )

    def health(self) -> dict:
        return {
            "status": "ok",
            "kind": "policy_server_pi05",
            "checkpoint": str(self.checkpoint),
            "chunk_size": self.chunk_size,
            "n_action_steps": self.n_action_steps,
            "action_dim": self.action_dim,
            "requests_served": self.requests_served,
        }

    def _resize_to_128(self, image: np.ndarray) -> np.ndarray:
        from PIL import Image

        img = Image.fromarray(np.asarray(image, dtype=np.uint8), mode="RGB")
        img = img.resize((self.image_size, self.image_size), Image.Resampling.BILINEAR)
        return np.asarray(img, dtype=np.uint8)

    def _build_raw_batch(
        self, observation: dict[str, np.ndarray], task_description: str
    ) -> dict[str, Any]:
        torch = self._torch
        raw: dict[str, Any] = {"task": task_description}
        for camera_key, lerobot_key in CAMERA_TO_LEROBOT_KEY.items():
            image = self._resize_to_128(observation[camera_key])
            # CHW float32 [0, 1], matching LeRobot's own VISUAL feature convention.
            tensor = torch.from_numpy(image.copy()).permute(2, 0, 1).float() / 255.0
            raw[lerobot_key] = tensor
        # State field order CONFIRMED 2026-09-08 against the actual RoboCasa
        # training data conversion script
        # (robocasa-benchmark/openpi's examples/robocasa/
        # convert_robocasa_to_lerobot.py): state = concat([
        #   robot0_base_to_eef_pos(3), robot0_base_to_eef_quat(4),
        #   robot0_base_pos(3), robot0_base_quat(4), robot0_gripper_qpos(2)])
        # -- i.e. BASE-RELATIVE eef pose first, gripper LAST. This
        # supersedes the earlier (proprio + proprio_ext) guess, which put
        # the ABSOLUTE eef pose first and gripper first too -- confirmed
        # wrong by the first 24x5 coarse gate (18.3% overall, but a
        # striking pattern: ALL 8 precision pick-and-place tasks scored
        # exactly 0/5 while push/turn/open/close tasks partially
        # succeeded -- exactly what a wrong EEF-position input produces,
        # since PnP is far more sensitive to precise reach/grasp than a
        # door/drawer/button/knob interaction is).
        proprio = np.asarray(
            observation["proprio"], dtype=np.float64
        )  # [gripper_qpos(2), eef_pos(3), eef_quat(4)]
        proprio_ext = observation.get("proprio_ext")
        proprio_base_rel = observation.get("proprio_base_rel")
        if proprio_ext is None or proprio_base_rel is None:
            raise RuntimeError(
                "pi05 requires both 'proprio_ext' (base_pos+base_quat) and 'proprio_base_rel' "
                "(base_to_eef_pos+base_to_eef_quat) in the observation -- confirm the RoboCasa "
                "env is a MobileRobot (robots=PandaMobile)."
            )
        proprio_ext = np.asarray(proprio_ext, dtype=np.float64)  # [base_pos(3), base_quat(4)]
        proprio_base_rel = np.asarray(
            proprio_base_rel, dtype=np.float64
        )  # [base_to_eef_pos(3), base_to_eef_quat(4)]
        gripper_qpos = proprio[0:2]
        state = np.concatenate([proprio_base_rel, proprio_ext, gripper_qpos]).astype(np.float32)
        if state.shape != (16,):
            raise RuntimeError(f"pi05 requires a 16-dim state; got {state.shape}")
        raw["observation.state"] = torch.from_numpy(state)
        return raw

    def infer(self, request: Any) -> Any:
        from robouse_rsi.integrations.transport.inference.protocol import InferenceResponse

        torch = self._torch
        started = time.monotonic()
        seeds = np.asarray(list(request.seeds), dtype=np.int64)
        raw_batch = self._build_raw_batch(request.observation, request.task_description)

        actions_per_seed = []
        with self._lock, torch.no_grad():
            for seed in seeds:
                torch.manual_seed(int(seed))
                batch = self.preprocessor(dict(raw_batch))
                for key, value in list(batch.items()):
                    if isinstance(value, torch.Tensor) and value.ndim in (1, 3):
                        batch[key] = value.unsqueeze(0)  # add batch dim
                batch = {
                    k: (v.to(self.device) if isinstance(v, torch.Tensor) else v)
                    for k, v in batch.items()
                }
                chunk = self.policy.predict_action_chunk(batch)  # (1, chunk_size, action_dim)
                chunk = self.postprocessor(
                    chunk.squeeze(0)
                )  # unnormalize -> (chunk_size, action_dim)
                actions_per_seed.append(chunk.detach().cpu().to(torch.float64).numpy())
            self.requests_served += 1

        actions = np.stack(actions_per_seed, axis=0)  # (K, chunk_size, action_dim)
        values = np.zeros(len(seeds), dtype=np.float64)
        return InferenceResponse(
            request_id=request.request_id,
            seeds=seeds,
            actions=actions,
            values=values,
            selected_index=0,
            elapsed_seconds=time.monotonic() - started,
            future_images={},
        )


class Model(PI05Backend, BasePolicy):
    def __init__(self, config):
        super().__init__(Path(config["weights"]), device=config.get("device", "cuda"))
        self._observation = None

    def reset(self):
        self._observation = None
        self.policy.reset()

    def get_action(self):
        from uuid import uuid4

        from robouse_rsi.integrations.transport.inference.protocol import InferenceRequest

        obs = self._observation
        if obs is None:
            raise RuntimeError("update_obs must precede get_action")
        if isinstance(obs, dict):
            obs = InferenceRequest(
                request_id=uuid4().hex,
                task_description=obs["instruction"],
                seed=int(obs.get("seed", 0)),
                num_queries=1,
                num_denoising_steps_action=int(obs.get("denoising_steps", 10)),
                return_future_images=False,
                observation=obs["observation"],
            )
        return self.infer(obs).selected_actions

    def close(self):
        self._observation = None
        self.policy = None
