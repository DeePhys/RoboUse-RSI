# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by OpenRSI.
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
