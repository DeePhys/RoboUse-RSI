# Adapted from HexaShell (Apache-2.0) by RoboUse-RSI contributors.

"""Define the arm chains, bases, gripper readings, table height and step duration for the
dual-arm rig.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import robouse_rsi.config.robotics.robodojo_x5 as x5

ASSETS = x5.ROBOT_MODEL_ROOT


@dataclass(frozen=True, eq=False)
class GripperModel:
    """How a gripper's reading (0 closed .. 1 open) relates to its fingers."""

    #: metres between the finger pads for a reading, while squeezing (True) or not
    gap: Callable[[float, bool], float]
    #: a squeezing gripper reading at most this has closed fully: there is nothing between the pads
    closed: float
    #: a squeezing gripper reading at least this has hardly closed: the fingers are blocked
    jammed: float
    #: the reading runs ahead of the fingers while they open (it is the command, not the fingers)
    leads: bool
    #: the gap between the pads when fully open (m)
    open_gap_m: float


@dataclass(frozen=True, eq=False)
class Rig:
    """Two arms of the X5 family beside (or on) a table.  Compared by identity, so it can key caches."""

    name: str
    #: arm name -> (base position (x, y, z), heading about world z in radians) in the world
    bases: dict
    #: the URDF with each arm's chain, and the chain's last link (the flange) per arm
    urdf: Path
    tips: dict
    #: joint ranges the motions keep to (radians), joint1..joint6
    joint_ranges: tuple
    #: the grasp point (between the pads) and the fingertips: this far along the flange's x axis
    grasp_reach: float
    tip_reach: float
    #: the table top: height and extent in world x and y (metres)
    table_z: float
    table_x: tuple
    table_y: tuple
    gripper: GripperModel
    #: simulated seconds one step of ``wait`` holds still
    step_s: float
    arms: tuple = ("left", "right")

    def on_table(self, z: float, x: tuple | None = None, y: tuple | None = None) -> Rig:
        """The same rig with the table top at height ``z`` (and, given, another extent)."""
        return dataclasses.replace(
            self,
            table_z=float(z),
            table_x=tuple(x or self.table_x),
            table_y=tuple(y or self.table_y),
        )


ROBODOJO = Rig(
    name="robodojo",
    bases=dict(x5.ARM_BASES),
    urdf=ASSETS / "X5A.urdf",
    tips={"left": "link6", "right": "link6"},
    joint_ranges=x5.JOINT_RANGES,
    grasp_reach=x5.GRASP_REACH,
    tip_reach=x5.TIP_REACH,
    table_z=x5.TABLE_Z,
    table_x=x5.TABLE_X,
    table_y=x5.TABLE_Y,
    # The applied gripper command can lead the physical opening.
    gripper=GripperModel(gap=x5.finger_gap, closed=0.01, jammed=0.78, leads=True, open_gap_m=0.089),
    step_s=x5.SECONDS_PER_ACTION,
    arms=x5.ARMS,
)
