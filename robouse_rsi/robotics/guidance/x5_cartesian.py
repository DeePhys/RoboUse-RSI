# Adapted from RoboProbe (Apache-2.0); see LICENSE.
"""Model-facing ARX X5 Cartesian notes derived from motion limits and mounting geometry."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from robouse_rsi.robotics.guidance.x5_joints import MOUNTING_HEADER, format_mounting_notes
from robouse_rsi.robotics.motion.cartesian import GRASP_REACH_M, JAW_DEPTH_M, TABLE_SURFACE_Z

#: Lowest grasp point a straight-down jaw can reach before the table stops it.
_TABLETOP_FLOOR_Z = TABLE_SURFACE_Z + JAW_DEPTH_M / 2

ARX_X5_EEF_DOCS = f"""Two identical 6-DoF ARX X5 arms, prefixed left_ and right_, each with a
parallel-jaw gripper. World frame: +z is up, both bases face world +y (see the
mounting note below), and +x is the lateral axis with the left arm on the -x
side. The table surface is at z = {TABLE_SURFACE_Z:.3f}; each grasp point reaches about
{GRASP_REACH_M:.2f} m from its own base.
Every position, commanded and reported, is the point between the jaws;
no tool offset is yours to add. The jaws are {JAW_DEPTH_M * 1000:.0f} mm deep along the tool axis.
A straight-down grasp reaches no lower than z = {_TABLETOP_FLOOR_Z:.4f}
before the jaw geometry intersects the table. This geometric limit is not a
recommended grasp target or a guarantee that a requested pose is reachable.
Gripper 0 is fully closed and 1 is fully open. Contact may prevent a commanded
closure from being fully achieved. Each wrist camera moves with its own arm.
Per-dimension bounds only reject gross magnitude errors. A pose inside those
bounds can still be rejected by the Cartesian planner. Both arms named in one
call are planned as a unit and refused as one if either plan is invalid.
Read actual execution receipts and fresh observations after each call.
Task completion and any return-to-origin requirement come from the benchmark's
current instruction and public task rules. No successful trajectory, preferred
grasp or empirically tuned correction sequence is supplied by these notes."""


def build_arx_x5_eef_docs(mount_poses: Mapping[str, Sequence[float]] | None = None) -> str:
    """Cartesian operating notes, with the same live mounting appendix as joint docs."""
    mounting = format_mounting_notes(mount_poses or {})
    if not mounting:
        return ARX_X5_EEF_DOCS
    return ARX_X5_EEF_DOCS + "\n\n" + mounting


def eef_docs_from_joint_docs(joint_docs: str) -> str:
    """Keep the live mounting appendix, replace the joint cheat-sheet."""
    _, found, rest = joint_docs.partition(MOUNTING_HEADER)
    if not found:
        return ARX_X5_EEF_DOCS
    return ARX_X5_EEF_DOCS + "\n\n" + MOUNTING_HEADER + rest
