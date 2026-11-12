"""Lossless RoboDojo joint-action mapping to RoboScope's public contract."""

import numpy as np


def encode_observation(raw, episode_id, step):
    from roboscope_kit import Observation

    state, vision = raw["state"], raw["vision"]
    joints = []
    poses = []
    for side in ("left", "right"):
        joints.extend(
            (
                np.asarray(state[f"{side}_arm_joint_state"], dtype=np.float32).reshape(6),
                np.asarray(state[f"{side}_ee_joint_state"], dtype=np.float32).reshape(1),
            )
        )
        poses.append(np.asarray(state[f"{side}_ee_pose"], dtype=np.float32).reshape(7))
    instruction = raw.get("instruction") or ""
    if isinstance(instruction, (list, tuple)):
        instruction = instruction[0] if instruction else ""
    features = {
        "state.joints": np.concatenate(joints),
        "state.ee_pose": np.concatenate(poses),
        "language.instruction": str(instruction),
    }
    for name, camera in (
        ("head", "cam_head"),
        ("left_wrist", "cam_left_wrist"),
        ("right_wrist", "cam_right_wrist"),
    ):
        frame = np.asarray(vision[camera]["color"])
        if frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[-1] != 3:
            raise ValueError(f"Expected uint8 RGB camera {camera}")
        features[f"images.{name}"] = np.ascontiguousarray(frame)
    return Observation(episode_id=episode_id, step=step, features=features)


def decode_observation(observation):
    features = observation.features
    joints, poses = features["state.joints"], features["state.ee_pose"]
    return {
        "instruction": features["language.instruction"],
        "state": {
            "left_arm_joint_state": joints[:6],
            "left_ee_joint_state": joints[6:7],
            "right_arm_joint_state": joints[7:13],
            "right_ee_joint_state": joints[13:14],
            "left_ee_pose": poses[:7],
            "right_ee_pose": poses[7:14],
        },
        "vision": {
            "cam_head": {"color": features["images.head"]},
            "cam_left_wrist": {"color": features["images.left_wrist"]},
            "cam_right_wrist": {"color": features["images.right_wrist"]},
        },
    }


def encode_actions(actions):
    rows = [
        np.concatenate(
            [
                np.asarray(action[name], dtype=np.float32).reshape(size)
                for name, size in (
                    ("left_arm_joint_state", 6),
                    ("left_ee_joint_state", 1),
                    ("right_arm_joint_state", 6),
                    ("right_ee_joint_state", 1),
                )
            ]
        )
        for action in actions
    ]
    if not rows:
        raise ValueError("Policy returned an empty action chunk")
    return np.stack(rows)


def decode_actions(rows):
    rows = np.asarray(rows, dtype=np.float32)
    if rows.ndim == 1:
        rows = rows[None]
    if rows.ndim != 2 or not len(rows) or rows.shape[1] != 14 or not np.isfinite(rows).all():
        raise ValueError("RoboScope policy must return finite nonempty [T, 14] actions")
    return [
        {
            "left_arm_joint_state": row[:6],
            "left_ee_joint_state": row[6:7],
            "right_arm_joint_state": row[7:13],
            "right_ee_joint_state": row[13:14],
        }
        for row in rows
    ]
