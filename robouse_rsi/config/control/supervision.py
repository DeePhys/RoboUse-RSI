"""Shared bounds for the bounded nudge/rotate/gripper repair capability."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RepairLimits:
    max_primitives: int = 4
    translation_bound: float = 0.05
    rotation_bound: float = 0.35
    step_budget: int = 40


REPAIR_LIMITS = RepairLimits()
