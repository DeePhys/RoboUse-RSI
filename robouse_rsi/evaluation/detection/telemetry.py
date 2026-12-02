"""Measured tracking and movement findings; these do not establish collision or grasp."""

import math

from robouse_rsi.evaluation.detection.types import DetectionOutput


def telemetry_findings(chunks, *, joint_error_rad=0.15, minimum_motion_cm=0.5):
    """Inspect the last telemetry chunk, keeping the legacy thresholds and precedence.

    Missing measurements are unknown, never treated as zero movement.
    Confidence refers to the measured discrepancy, not its physical cause.
    """
    if not chunks:
        return []
    if not all(math.isfinite(v) and v > 0 for v in (joint_error_rad, minimum_motion_cm)):
        raise ValueError("Telemetry thresholds must be finite and positive")
    last = chunks[-1]
    per_arm = last.get("track_err_arm_rad")
    error = last.get("track_err_rad")
    arms = {
        side: float(value)
        for side, value in zip(("left", "right"), per_arm or [])
        if value is not None and math.isfinite(float(value)) and float(value) > joint_error_rad
    }
    if arms:
        who = " and ".join(f"the {side} arm ({value} rad)" for side, value in arms.items())
        return [
            DetectionOutput(
                True,
                1.0,
                f"The last chunk ended with {who} away from its commanded joint target; "
                "the cause is not determined by tracking error alone.",
                category="tracking",
                label="joint_error",
                source="telemetry",
                details={"errors_rad": arms, "threshold_rad": joint_error_rad},
            )
        ]
    if error is not None and math.isfinite(float(error)) and float(error) > joint_error_rad:
        return [
            DetectionOutput(
                True,
                1.0,
                f"The last chunk ended {error} rad away from its commanded joint target; "
                "the cause is not determined by tracking error alone.",
                category="tracking",
                label="joint_error",
                source="telemetry",
                details={"error_rad": error, "threshold_rad": joint_error_rad},
            )
        ]
    moved = last.get("moved_cm") or []
    if (
        len(moved) == 2
        and all(v is not None and math.isfinite(float(v)) for v in moved)
        and max(float(v) for v in moved) < minimum_motion_cm
    ):
        return [
            DetectionOutput(
                True,
                1.0,
                f"Neither hand moved more than {minimum_motion_cm:g} cm in the last chunk.",
                category="motion",
                label="low_motion",
                source="telemetry",
                details={"moved_cm": moved, "threshold_cm": minimum_motion_cm},
            )
        ]
    return []


def cartesian_telemetry_findings(chunks):
    """Report commanded/measured displacement discrepancies without inferring a cause."""
    if not chunks:
        return []
    last = chunks[-1]
    commanded, measured = last.get("cmd_dpos_cm"), last.get("moved_cm")
    if not commanded or measured is None:
        return []
    values = [float(value) for value in commanded]
    measured = float(measured)
    if not all(math.isfinite(value) for value in [*values, measured]):
        return []
    want = max(abs(value) for value in values)
    if want < 3.0 or measured >= 1.0:
        return []
    return [
        DetectionOutput(
            True,
            1.0,
            f"The last chunk commanded up to {want:.1f} cm of motion but the hand moved {measured:g} cm.",
            category="motion",
            label="command_motion_discrepancy",
            source="telemetry",
            details={"commanded_cm": want, "moved_cm": measured},
        )
    ]
