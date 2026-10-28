"""Scalar and vector validation helpers for robot-facing inputs."""
import math
from collections.abc import Iterable


def vector3(values: Iterable[float]) -> list[float]:
    """Return a finite three-vector before any remote action is sent."""
    result = [float(value) for value in values]
    if len(result) != 3 or not all(math.isfinite(value) for value in result):
        raise ValueError("expected three finite coordinates")
    return result


def positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def gripper_value(value: str | float) -> str | float:
    """Use the same open/close convention as the upstream rex CLI."""
    return {"open": -1.0, "close": 1.0}.get(value, value)
