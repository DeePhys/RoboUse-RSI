"""Shared prepare observation implementation."""

from collections.abc import Mapping
from typing import Any

import numpy as np


def prepare_arm_observation(
    obs: Mapping[str, Any], flip_images: bool = False
) -> dict[str, np.ndarray]:
    """Mirror the pinned official evaluator's RoboCasa preprocessing."""
    camera_mapping = {
        "primary_image": "robot0_agentview_left_image",
        "secondary_image": "robot0_agentview_right_image",
        "wrist_image": "robot0_eye_in_hand_image",
    }
    observation: dict[str, np.ndarray] = {}
    for output_key, input_key in camera_mapping.items():
        if input_key not in obs:
            raise KeyError(f"RoboCasa observation is missing {input_key!r}")
        image = np.asarray(obs[input_key])
        if flip_images:
            image = np.flipud(image)
        observation[output_key] = image
    try:
        observation["proprio"] = np.concatenate(
            (
                np.asarray(obs["robot0_gripper_qpos"]),
                np.asarray(obs["robot0_eef_pos"]),
                np.asarray(obs["robot0_eef_quat"]),
            )
        )
    except KeyError as exc:
        raise KeyError(f"RoboCasa observation is missing {exc.args[0]!r}") from exc
    return observation


def prepare_observation(obs, flip_images=False):
    """Include mobile-base state when the native observation provides it."""
    observation = prepare_arm_observation(obs, flip_images)
    if "robot0_base_pos" in obs and "robot0_base_quat" in obs:
        observation["proprio_ext"] = np.concatenate(
            (np.asarray(obs["robot0_base_pos"]), np.asarray(obs["robot0_base_quat"]))
        ).astype(np.float64)
    if "robot0_base_to_eef_pos" in obs and "robot0_base_to_eef_quat" in obs:
        observation["proprio_base_rel"] = np.concatenate(
            (np.asarray(obs["robot0_base_to_eef_pos"]), np.asarray(obs["robot0_base_to_eef_quat"]))
        ).astype(np.float64)
    return observation


def _grasped_object_names(env: Any) -> list[str]:
    """Return privileged labels for storage only; these never enter inference."""
    objects = getattr(env, "objects", {})
    robots = getattr(env, "robots", ())
    if not isinstance(objects, Mapping) or not robots:
        return []
    gripper = getattr(robots[0], "gripper", None)
    if gripper is None:
        return []
    grasped = []
    for name, model in objects.items():
        try:
            if env._check_grasp(gripper, model):
                grasped.append(str(name))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return sorted(grasped)


def _gripper_aperture(observation: Mapping[str, np.ndarray]) -> float:
    return float(np.linalg.norm(np.asarray(observation["proprio"], dtype=np.float64)[:2]))


def _camera_names() -> dict[str, str]:
    from robouse_rsi.integrations.benchmarks.rendering.cameras import CAMERA_ROBOSUITE_NAMES

    return dict(CAMERA_ROBOSUITE_NAMES)
