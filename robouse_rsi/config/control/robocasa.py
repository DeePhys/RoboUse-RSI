"""Native RoboCasa recovery control parameters and limits."""

import os

DEFAULT_CAMERA_KEYS = ("primary", "secondary", "wrist")

MAIN_CAMERA = "primary"

DEFAULT_PORT = 8410

DEFAULT_RENDER_SIZE = 512

COSMOS_NUM_CANDIDATES = 4

MOVE_TO_STEP_CLIP = 0.02

MOVE_TO_MAX_STEPS = 200

MOVE_TO_TOL = 0.012

LIFT_STEP_CLIP = 0.02

LIFT_MAX_STEPS = 80

GRIPPER_STEPS = 10

GRIP_EMPTY_W = 0.012

GRIP_EMPTY_W_MUG = 0.004

GRIP_NOTEMPTY_W = 0.018

ANCHOR_TOL_M = 0.08

RECALL_MAX_M = 0.60

MOVE_TO_FREE_MAX_M = float(os.environ.get("MOVE_TO_FREE_MAX_M", "0.40"))

AIM_MAX_BOTTOM_M = float(os.environ.get("AIM_MAX_BOTTOM_M", "0.04"))

AIM_MIN_PIX_FIXED = int(os.environ.get("AIM_MIN_PIX_FIXED", "40"))

AIM_RELOOK_R_M = float(os.environ.get("AIM_RELOOK_R_M", "0.30"))

PIXEL_FRAME = float(os.environ.get("PIXEL_FRAME", "1000"))

AIM_MAX_TILT_DEG = float(os.environ.get("AIM_MAX_TILT_DEG", "25"))

AIM_MAX_STEPS = int(os.environ.get("AIM_MAX_STEPS", "320"))

MAX_RESETS = int(os.environ.get("MAX_RESETS", "5"))

BASE_MAX_STEPS = 8

BASE_MAX_CMD = 0.5

MAX_STEP_M = 0.05

CONTACT_FORCE_ABORT_N = float(os.environ.get("CONTACT_FORCE_ABORT_N", "40"))

MAX_STEP_RAD = 0.35

ROTATE_SUBSTEPS = 12

COSMOS_SEED_ORIGIN = 7_000_000

_BLOWUP_TASK_PREFIXES = (
    "TurnOnMicrowave",
    "TurnOffMicrowave",
    "CoffeePressButton",
    "CoffeeServeMug",
    "CoffeeSetupMug",
    "TurnOnStove",
    "TurnOffStove",
)

_BLOWUP_MOVE_TO_MAX_M = 0.06

_FAULT_STOPS = ("servo_missed", "overshoot", "move_clipped")
