"""Validation conventions specific to robot tool commands."""

from robouse_rsi.utils.validation.values import finite_number


def gripper_value(value: str | float) -> str | float:
    """RPC primitives use -1=open, +1=closed, or hold to preserve the target."""
    if isinstance(value, str):
        if value == "hold":
            return value
        if value in ("open", "close"):
            return {"open": -1.0, "close": 1.0}[value]
        raise ValueError("gripper must be open, close, hold or a number in [-1, 1]")
    number = finite_number(value, "gripper")
    if not -1 <= number <= 1:
        raise ValueError("gripper must be in [-1, 1]")
    return number
