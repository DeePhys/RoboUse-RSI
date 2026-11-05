"""Explicit observation encoders for delegated policy services."""


def policy_observation(observation, instruction, format):
    if format == "robodojo":
        cameras = {
            "overview": "cam_head",
            "left_hand": "cam_left_wrist",
            "right_hand": "cam_right_wrist",
        }
        return {
            "instruction": instruction,
            "state": dict(observation.robot_state),
            "vision": {cameras.get(k, k): {"color": v} for k, v in observation.images.items()},
            "astra_meta": {"step": observation.step},
        }
    if format == "libero":
        return {
            "main_images": observation.images["overview"][:, ::-1].copy(),
            "wrist_images": observation.images["wrist"][:, ::-1].copy(),
            "states": observation.robot_state["states"],
            "task_descriptions": instruction,
        }
    if format == "canonical":
        return {
            "instruction": instruction,
            "step": observation.step,
            "robot_state": dict(observation.robot_state),
            "images": dict(observation.images),
        }
    raise ValueError(f"No policy observation adapter for {format}")
