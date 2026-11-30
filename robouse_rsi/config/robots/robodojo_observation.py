# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Camera and proprioceptive fields of the RoboDojo observation contract."""

CAMERAS = ("cam_head", "cam_left_wrist", "cam_right_wrist")
STATE_KEYS = (
    "left_arm_joint_state",
    "left_ee_joint_state",
    "left_ee_pose",
    "right_arm_joint_state",
    "right_ee_joint_state",
    "right_ee_pose",
)


# Model-facing description of this observation/action embodiment.
ARM_WORKSPACE_GUIDANCE = (
    "Use the left arm in the robot's left workspace and the right arm in its right workspace. "
    "Do not cross the arms."
)
ARM_POSTURE_GUIDANCE = (
    "Keep both arms in the selected elbow-up configuration and avoid downward elbow folding. "
    "Maintain configuration continuity throughout motion and leave a margin from full arm extension."
)
GRIPPER_GUIDANCE = (
    "Grippers use normalized opening targets: 0 fully closed, 1 fully open; keep 0 while holding. "
    "This is position control, not a force command. Reported gripper state is the previous "
    "command, not measured aperture or grasp success; judge retention from RGB."
)
DUAL_ARM_CONTROL_NOTES = (
    "EE means link6, not fingertip/TCP. EE poses use environment-origin positions with "
    "world-aligned axes, meters, and quaternions [w,x,y,z]. "
    + ARM_WORKSPACE_GUIDANCE
    + " "
    + ARM_POSTURE_GUIDANCE
    + " "
    + GRIPPER_GUIDANCE
)
