# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0.
# Adapted from robots/robodojo/tools.py and robots/libero/tools.py at
# RLinf/RPent 0e406bb96d670d0c18a4cea9a6ea047119661d19.
import math


class LiftGraspStop:
    """Require descent followed by ascent and a closed gripper.

    The caller chooses the observation cadence (every action or every chunk).
    A positive result is a grasp heuristic, never a benchmark success verdict.
    Each arm is described by explicit public state keys and a grip reduction.
    """

    def __init__(self, arms, *, descent=0.06, lift=0.04, closed=0.55, opened=None):
        self.validate_settings(arms, descent=descent, lift=lift, closed=closed, opened=opened)
        self.arms = dict(arms)
        self.descent = descent
        self.lift = lift
        self.closed = closed
        self.opened = opened
        self.track = {}
        self.matched_arm = None

    @staticmethod
    def validate_settings(arms, *, descent=0.06, lift=0.04, closed=0.55, opened=None):
        if not arms or any(v <= 0 or not math.isfinite(v) for v in (descent, lift, closed)):
            raise ValueError("Grasp stop needs arms and finite positive thresholds")
        if opened is not None and (not math.isfinite(opened) or opened >= closed):
            raise ValueError("Invalid lower gripper threshold")

    def update(self, observation):
        state = observation.robot_state
        for arm, keys in self.arms.items():
            z = float(state[keys["pose"]][2])
            grip_values = state[keys["gripper"]]
            grip = (
                sum(abs(float(v)) for v in grip_values)
                if keys.get("grip_reduction") == "sum_abs"
                else float(grip_values[0])
            )
            if not math.isfinite(z) or not math.isfinite(grip):
                raise ValueError("Non-finite grasp observation")
            trajectory = self.track.setdefault(
                arm, {"start_z": z, "min_z": z, "peak": z, "start_grip": grip}
            )
            trajectory["last_grip"] = grip
            if z < trajectory["min_z"]:
                trajectory["min_z"] = trajectory["peak"] = z
            else:
                trajectory["peak"] = max(trajectory["peak"], z)
            if (
                trajectory["start_z"] - trajectory["min_z"] >= self.descent
                and trajectory["peak"] - trajectory["min_z"] >= self.lift
                and grip < self.closed
                and (self.opened is None or grip >= self.opened)
            ):
                self.matched_arm = arm
                return True
        return False

    def evidence(self):
        return {
            "grasp_detected": self.matched_arm is not None,
            "matched_arm": self.matched_arm,
            "arms": {arm: dict(values) for arm, values in self.track.items()},
        }
