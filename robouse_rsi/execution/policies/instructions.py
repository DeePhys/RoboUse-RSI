# Adapted from RoboICL (MIT); see licenses/RoboICL-MIT.txt.
"""Model-facing contracts for the dual-arm action-tensor executor."""

from robouse_rsi.config.robots.robodojo_observation import DUAL_ARM_CONTROL_NOTES


def action_tensor_instructions(c):
    """Describe actual action limits and feedback without choosing a task strategy."""
    prediction_contract = (
        f"Predict exactly {c.predict_horizon} steps per act; execute at most {c.execute_horizon}. "
        if c.fixed_predict_horizon
        else f"Predict 1..{c.predict_horizon} steps per act; execute at most {c.execute_horizon}. "
    )
    action_contract = (
        "action_space=ee_delta: each arm6=[dx,dy,dz,rx,ry,rz], world translation in meters "
        "and world rotation-vector increments in radians, not Euler angles. Start from the "
        "latest observed EE pose; within a chunk accumulate from the previous requested "
        "target: p_next=p_previous+dxyz, q_next=exp(rotvec)*q_previous. "
        f"Per step, translation norm <= {c.max_translation_m}m and rotation norm <= {c.max_rotation_rad}rad. "
        if c.action_space == "ee_delta"
        else "action_space=joint: each arm6 is an absolute joint target in radians. "
        f"Per step, joint change <= {c.max_joint_increment_rad}rad. "
    )
    feedback = (
        "Tool images show the current observation after the executed prefix. "
        if c.feedback_frames == 1
        else "Tool images show sampled, already executed observations. "
    )
    execution = (
        "Each action row has 14 numbers: [left6,left_gripper,right6,right_gripper]. "
        "Use at most six decimal places. "
        + action_contract
        + prediction_contract
        + "Commands run at 25Hz. After a tracking-guard interruption, replan from the latest observation. "
        "Tool receipts identify executed steps and discarded suffixes; rejected acts execute zero steps. "
        "Small tracking residuals do not prove grasping or completion. " + feedback
    )
    guard = ""
    if c.ik_continuity_guard:
        guard = (
            f"Before each LIVE EE action, the controller rejects IK solutions with a joint "
            f"change greater than {c.max_joint_increment_rad} rad from the observed joints "
            "or the preceding accepted IK target. A rejected action moves neither arm nor gripper; "
            "the remaining chunk is discarded. Use the receipt to distinguish the executed prefix "
            "from rejected actions, and replan with smaller increments or another approach."
        )
    return {"robot": DUAL_ARM_CONTROL_NOTES, "execution": execution, "guard": guard}
