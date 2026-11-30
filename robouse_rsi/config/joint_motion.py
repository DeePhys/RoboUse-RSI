"""Per-executor joint timing and settling settings; no process environment state."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class JointMotionSettings:
    joint_speed: float = 5.0
    joint_acceleration: float = 10.0
    settle_tolerance: float = 0.01
    settle_max_steps: int = 10
    gripper_steps: int = 8

    def __post_init__(self):
        for name in ("joint_speed", "joint_acceleration", "settle_tolerance"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")
        for name, minimum in (("settle_max_steps", 0), ("gripper_steps", 1)):
            value = getattr(self, name)
            if type(value) is not int or value < minimum:
                raise ValueError(f"{name} must be an integer >= {minimum}")
