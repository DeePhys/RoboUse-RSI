"""Native parameters and legacy execution-profile defaults."""

import os

MAX_STEP_M = float(os.environ.get("RD_MAX_STEP_M", "0.05"))


MAX_STEP_RAD = float(os.environ.get("RD_MAX_STEP_RAD", "0.35"))


MOVE_TO_STEP_CLIP = float(os.environ.get("RD_MOVE_STEP_CLIP", "0.02"))


MOVE_TO_MAX_STEPS = int(os.environ.get("RD_MOVE_MAX_STEPS", "40"))


MOVE_TO_TOL = float(os.environ.get("RD_MOVE_TOL", "0.005"))


OVERSHOOT_RATIO = float(os.environ.get("RD_OVERSHOOT_RATIO", "3.0"))


GRIP_EMPTY_NORM = float(os.environ.get("RD_GRIP_EMPTY", "0.05"))


GRIPPER_STEPS = int(os.environ.get("RD_GRIPPER_STEPS", "4"))


MAX_RESETS = int(os.environ.get("MAX_RESETS", "5"))


ROTATE_SUBSTEPS = int(os.environ.get("RD_ROTATE_SUBSTEPS", "6"))


INTERVENE_CHARGES_STEP_LIM = os.environ.get("INTERVENE_CHARGES_STEP_LIM", "0") == "1"


_OBJECT_DICTS: tuple[str, ...] = (
    "_rigid_and_dynamic_objects",
    "_articulation_objects",
    "_garment_objects",
    "_geometry_objects",
    "_fluid_objects",
)


_UNSNAPSHOTTABLE_DICTS: frozenset[str] = frozenset({"_garment_objects", "_fluid_objects"})


_REWARD_STATE_FIELDS: tuple[str, ...] = (
    "check_list",
    "final_check_list",
    "query_list",
    "trigger_check_list",
    "trigger_query_list",
    "score_list",
    "score_achieved",
    "score_completed_count",
    "score_meta",
    "score_trigger_meta",
    "final_score_list",
    "final_score_achieved",
    "final_score_completed_count",
    "final_score_meta",
    "_gated_score_lst",
)
