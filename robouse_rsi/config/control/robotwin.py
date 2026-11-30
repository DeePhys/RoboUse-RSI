"""Native parameters and legacy execution-profile defaults."""

import os

MAX_STEP_M = float(os.environ.get("RT_MAX_STEP_M", "0.05"))


MAX_TOTAL_M = float(
    os.environ.get(
        "RT_MAX_TOTAL_M", "1.5" if os.environ.get("RT_MOTION", "path") == "path" else "0.25"
    )
)


MAX_STEP_RAD = float(os.environ.get("RT_MAX_STEP_RAD", "0.35"))


MOVE_TO_STEP_CLIP = float(os.environ.get("RT_MOVE_STEP_CLIP", "0.02"))


MOVE_TO_MAX_STEPS = int(os.environ.get("RT_MOVE_MAX_STEPS", "40"))


MOVE_TO_TOL = float(os.environ.get("RT_MOVE_TOL", "0.005"))


FINE_TOL = float(os.environ.get("RT_FINE_TOL", "0.002"))


FINE_MAX_STEPS = int(os.environ.get("RT_FINE_MAX_STEPS", "2"))


AIM_WINDUP_M = float(os.environ.get("RT_AIM_WINDUP_M", "0.01"))


ROT_TOL = float(os.environ.get("RT_ROT_TOL", "0.08"))


NEAR_TOL = float(os.environ.get("RT_NEAR_TOL", "0.015"))


NEAR_MIN_FRAC = float(os.environ.get("RT_NEAR_MIN_FRAC", "0.6"))


OVERSHOOT_RATIO = float(os.environ.get("RT_OVERSHOOT_RATIO", "3.0"))


GRIP_EMPTY_NORM = float(os.environ.get("RT_GRIP_EMPTY", "0.05"))


GRIPPER_STEPS = int(os.environ.get("RT_GRIPPER_STEPS", "4"))


MOTION_MODE = os.environ.get("RT_MOTION", "path")


PATH_SUBSTEPS = int(os.environ.get("RT_PATH_SUBSTEPS", "25"))


PATH_SETTLE = int(os.environ.get("RT_PATH_SETTLE", "6"))


PATH_OK_M = float(os.environ.get("RT_PATH_OK_M", "0.02"))


PATH_OK_RAD = float(os.environ.get("RT_PATH_OK_RAD", "0.26"))


MAX_RESETS = int(os.environ.get("MAX_RESETS", "5"))


INTERVENE_CHARGES_STEP_LIM = os.environ.get("INTERVENE_CHARGES_STEP_LIM", "1") == "1"


CONTROL_POINT = os.environ.get("RT_CONTROL_POINT", "tcp").strip().lower()


TCP_OFFSET_M = 0.12


_SIDES = ("left", "right")


_SCALAR_DENYLIST = frozenset(
    {
        "render_freq",
        "save_data",
        "save_dir",
        "save_freq",
        "eval_video_path",
        "eval_mode",
        "task_name",
        "ep_num",
        "FRAME_IDX",
        "need_plan",
        "need_topp",
        "data_type",
        "instruction",
        "step_lim",  # step_lim handled explicitly
    }
)


_DEFAULT_CAMERA_ALIASES = {
    "head_camera": "primary",
    "front_camera": "secondary",
    "left_camera": "left_wrist",
    "right_camera": "right_wrist",
}
