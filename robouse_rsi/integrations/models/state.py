# Adapted from XPolicyLab; see LICENSE.
import json

import numpy as np

from robouse_rsi.config.paths import benchmark_root


def _validate_config(action_type: str, robot_action_dim_info: dict, source_type: str):
    """Validate the action representation, arm and end-effector dimensions and state source.
    Return their normalized configuration.
    """
    if action_type not in {"joint", "ee"}:
        raise ValueError(
            f"Unsupported action_type: {action_type!r}. Supported values are 'joint' and 'ee'."
        )

    if source_type not in {"obs", "dataset"}:
        raise ValueError(
            f"Unsupported source_type: {source_type!r}. Supported values are 'obs' and 'dataset'."
        )

    if "arm_dim" not in robot_action_dim_info or "ee_dim" not in robot_action_dim_info:
        raise KeyError("robot_action_dim_info must contain both 'arm_dim' and 'ee_dim'.")

    arm_dims = robot_action_dim_info["arm_dim"]
    ee_dims = robot_action_dim_info["ee_dim"]

    if not isinstance(arm_dims, (list, tuple)) or not isinstance(ee_dims, (list, tuple)):
        raise TypeError("'arm_dim' and 'ee_dim' must be list or tuple.")

    if len(arm_dims) != len(ee_dims):
        raise ValueError(
            f"'arm_dim' and 'ee_dim' must have the same length, "
            f"got {len(arm_dims)} and {len(ee_dims)}."
        )

    if len(arm_dims) not in {1, 2}:
        raise ValueError(
            f"Only single-arm or dual-arm robots are supported, got {len(arm_dims)} arms."
        )

    if any(d <= 0 for d in arm_dims) or any(d <= 0 for d in ee_dims):
        raise ValueError("All dimensions in 'arm_dim' and 'ee_dim' must be positive.")

    # Cartesian poses are [x, y, z, qw, qx, qy, qz], independent of joint DOF.
    if action_type == "ee":
        arm_dims = [7] * len(arm_dims)

    return list(arm_dims), list(ee_dims), len(arm_dims)


def _get_state_keys(action_type: str, num_arms: int, source_type: str):
    """Select arm and end-effector state keys for the configured observation or dataset
    schema.
    """
    suffix = "" if source_type == "obs" else "s"

    if num_arms == 1:
        arm_keys = [f"joint_state{suffix}"] if action_type == "joint" else [f"ee_pose{suffix}"]
        ee_keys = [f"ee_joint_state{suffix}"]
    else:
        if action_type == "joint":
            arm_keys = [
                f"left_arm_joint_state{suffix}",
                f"right_arm_joint_state{suffix}",
            ]
        else:
            arm_keys = [
                f"left_ee_pose{suffix}",
                f"right_ee_pose{suffix}",
            ]

        ee_keys = [
            f"left_ee_joint_state{suffix}",
            f"right_ee_joint_state{suffix}",
        ]

    return arm_keys, ee_keys


def _ensure_valid_state_array(name: str, value, expected_last_dim: int) -> np.ndarray:
    """Convert value to np.ndarray and validate only the last dimension."""
    arr = np.asarray(value)

    if arr.shape[-1] != expected_last_dim:
        raise ValueError(
            f"State field '{name}' last dim mismatch: "
            f"expected {expected_last_dim}, got {arr.shape[-1]}."
        )

    return arr


def pack_robot_state(
    obs: dict,
    action_type: str,
    robot_action_dim_info: dict,
    source_type: str = "obs",
    state_type: str = "state",
) -> np.ndarray:
    """Pack the last axis in arm order, placing each arm's end-effector state directly after
    that arm's state.
    """
    if state_type not in obs:
        raise KeyError(f"Input obs must contain a '{state_type}' field.")

    state_dict = obs[state_type]

    arm_dims, ee_dims, num_arms = _validate_config(action_type, robot_action_dim_info, source_type)
    arm_keys, ee_keys = _get_state_keys(action_type, num_arms, source_type)

    parts = []
    expected_prefix_shape = None

    for i, (arm_key, ee_key, arm_dim, ee_dim) in enumerate(
        zip(arm_keys, ee_keys, arm_dims, ee_dims)
    ):
        if arm_key not in state_dict:
            raise KeyError(f"Missing key '{arm_key}' in obs['state'] for arm {i}.")
        if ee_key not in state_dict:
            raise KeyError(f"Missing key '{ee_key}' in obs['state'] for arm {i}.")

        arm_value = _ensure_valid_state_array(arm_key, state_dict[arm_key], arm_dim)
        ee_value = _ensure_valid_state_array(ee_key, state_dict[ee_key], ee_dim)

        if arm_value.shape[:-1] != ee_value.shape[:-1]:
            raise ValueError(
                f"'{arm_key}' and '{ee_key}' must share the same prefix shape, "
                f"got {arm_value.shape[:-1]} and {ee_value.shape[:-1]}."
            )

        if expected_prefix_shape is None:
            expected_prefix_shape = arm_value.shape[:-1]
        elif arm_value.shape[:-1] != expected_prefix_shape:
            raise ValueError(
                "All state fields must share the same prefix shape. "
                f"Expected {expected_prefix_shape}, got {arm_value.shape[:-1]} for '{arm_key}'."
            )

        parts.append(np.concatenate([arm_value, ee_value], axis=-1))

    return np.concatenate(parts, axis=-1)


def unpack_robot_state(
    packed_state,
    action_type: str,
    robot_action_dim_info: dict,
    source_type: str = "obs",
):
    """Split packed state into arm and end-effector fields. Observations yield a dict per
    sample or a list for a batch. Datasets yield a dict of arrays.
    """
    arm_dims, ee_dims, num_arms = _validate_config(action_type, robot_action_dim_info, source_type)
    arm_keys, ee_keys = _get_state_keys(action_type, num_arms, source_type)

    packed = np.asarray(packed_state)
    expected_dim = sum(arm_dims) + sum(ee_dims)

    if packed.shape[-1] != expected_dim:
        raise ValueError(
            f"packed_state last dim mismatch: expected {expected_dim}, got {packed.shape[-1]}."
        )

    if source_type == "obs":
        assert packed.ndim <= 2, (
            f"When source_type='obs', packed_state.ndim must be <= 2, got {packed.ndim}."
        )

        def _unpack_single_action(single_action: np.ndarray) -> dict:
            result = {}
            offset = 0

            for arm_key, ee_key, arm_dim, ee_dim in zip(arm_keys, ee_keys, arm_dims, ee_dims):
                result[arm_key] = single_action[offset : offset + arm_dim]
                offset += arm_dim

                result[ee_key] = single_action[offset : offset + ee_dim]
                offset += ee_dim

            return result

        if packed.ndim == 1:
            return _unpack_single_action(packed)

        return [_unpack_single_action(single_action) for single_action in packed]

    result = {}
    offset = 0

    for arm_key, ee_key, arm_dim, ee_dim in zip(arm_keys, ee_keys, arm_dims, ee_dims):
        result[arm_key] = packed[..., offset : offset + arm_dim]
        offset += arm_dim

        result[ee_key] = packed[..., offset : offset + ee_dim]
        offset += ee_dim

    return result


def get_robot_action_dim_info(env_cfg_type):
    import yaml

    root = benchmark_root("robodojo") / "env_cfg"
    if not isinstance(env_cfg_type, str) or not env_cfg_type.isidentifier():
        raise ValueError("Invalid environment configuration name")
    config = yaml.safe_load((root / f"{env_cfg_type}.yml").read_text())
    return json.loads((root / "robot/_robot_info.json").read_text())[config["config"]["robot"]]
