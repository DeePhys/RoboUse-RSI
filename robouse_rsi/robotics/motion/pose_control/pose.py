# Adapted from HexaShell (Apache-2.0) by RoboUse-RSI contributors.

"""Express gripper pitch, yaw and roll in degrees. Pitch increases downward from horizontal,
yaw turns from world +y toward -x, and roll turns the fingers about the pointing axis.
"""

from __future__ import annotations

import math

import numpy as np

from robouse_rsi.robotics.representations.geometry3d import rot_x, rot_y, rot_z, wrap_deg

#: Below this horizontal share of the pointing direction the gripper counts as vertical.
_VERTICAL = math.sin(math.radians(1.0))


def rotation_of(pitch: float, yaw: float, roll: float) -> np.ndarray:
    r = math.radians
    return rot_z(r(90.0 + yaw)) @ rot_y(r(pitch)) @ rot_x(r(roll))


def angles_of(rot: np.ndarray) -> tuple[float, float, float]:
    """(pitch, yaw, roll) in degrees of a link6 rotation."""
    point = rot[:, 0]
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, -float(point[2])))))
    if math.hypot(point[0], point[1]) < _VERTICAL:
        # vertical: the closing axis lies on the table at heading yaw + 180 (roll reported as 0)
        close = rot[:, 1]
        yaw = math.degrees(math.atan2(-close[1], -close[0]))
        return round_angles(pitch, wrap_deg(yaw), 0.0)
    yaw = math.degrees(math.atan2(point[1], point[0])) - 90.0
    frame = rot_z(math.radians(90.0 + yaw)) @ rot_y(math.radians(pitch))
    rest = frame.T @ rot
    roll = math.degrees(math.atan2(rest[2, 1], rest[1, 1]))
    return round_angles(pitch, wrap_deg(yaw), wrap_deg(roll))


def round_angles(pitch: float, yaw: float, roll: float) -> tuple[float, float, float]:
    return (round(pitch, 2), round(yaw, 2), round(roll, 2))


def closing_axis_heading(rot: np.ndarray) -> float:
    """Heading (degrees, mod 180) of the line the fingers close along, projected on the table."""
    close = rot[:, 1]
    return math.degrees(math.atan2(close[1], close[0])) % 180.0


def finger_flip(rot: np.ndarray) -> np.ndarray:
    """The same pointing direction with the fingers turned half a turn (an empty gripper's twin)."""
    return rot @ rot_x(math.pi)
