# Derived from HexaShell (Apache-2.0); see licenses/HexaShell-NOTICE.txt.
# Adapted for OpenRSI: package imports and shared execution/recording boundaries.
"""Bounded, geometry-relative radial pinch with no automatic retry."""

import numpy as np

TOOL = {
    "name": "rim_grasp",
    "commands": [
        {
            "name": "rim_grasp",
            "budget": True,
            "help": "approach, pinch and lift at a measured circular edge",
            "args": [{"name": "arm", "positional": True, "choices": ["left", "right"]}]
            + [{"name": k, "type": "float", "required": True} for k in ("x", "y", "z", "radius")]
            + [
                {
                    "name": "side",
                    "default": "y_minus",
                    "choices": ["y_minus", "y_plus", "x_minus", "x_plus"],
                }
            ]
            + [
                {"name": k, "type": "float", "default": v}
                for k, v in (
                    ("inset", 0.014),
                    ("depth", 0.020),
                    ("clearance", 0.04),
                    ("lift", 0.12),
                    ("tilt", 40.0),
                )
            ],
        }
    ],
}


def grasp_geometry(args):
    center = np.array([float(args[k]) for k in ("x", "y", "z")])
    radius = float(args["radius"])
    inset, depth, clearance, lift = [
        float(args.get(k, v))
        for k, v in (("inset", 0.014), ("depth", 0.020), ("clearance", 0.04), ("lift", 0.12))
    ]
    if not np.isfinite(np.r_[center, radius, inset, depth, clearance, lift]).all():
        raise ValueError("all distances must be finite")
    if not (
        0.015 <= radius <= 0.20
        and 0 <= inset < radius / 2
        and 0 <= depth <= 0.025
        and 0.04 <= clearance <= 0.20
        and 0.04 <= lift <= 0.45
    ):
        raise ValueError("invalid radius, inset, depth, clearance or lift")
    side = args.get("side", "y_minus")
    directions = {
        "y_minus": [0, -1, 0],
        "y_plus": [0, 1, 0],
        "x_minus": [-1, 0, 0],
        "x_plus": [1, 0, 0],
    }
    if side not in directions or args.get("arm") not in ("left", "right"):
        raise ValueError("invalid arm or side")
    goal = center + (radius - inset) * np.array(directions[side]) - [0, 0, depth]
    # A radial pinch can let the opposite edge hang almost a diameter below
    # the TCP. Clear the original rim plane before any subsequent translation.
    lift = max(lift, 2 * radius + depth + 0.025)
    return goal, side[0], clearance, lift


def grasp_rotation(side, tilt, current):
    """Inward/down approach; closing axis is perpendicular in the radial plane."""
    tilt = float(tilt)
    if not np.isfinite(tilt) or not 0 <= tilt <= 55:
        raise ValueError("tilt must be finite and in [0, 55] degrees")
    outward = np.array(
        {
            "y_minus": [0.0, -1.0, 0.0],
            "y_plus": [0.0, 1.0, 0.0],
            "x_minus": [-1.0, 0.0, 0.0],
            "x_plus": [1.0, 0.0, 0.0],
        }[side]
    )
    theta = np.deg2rad(tilt)
    approach = -np.sin(theta) * outward + [0.0, 0.0, -np.cos(theta)]
    across = np.cos(theta) * outward + [0.0, 0.0, -np.sin(theta)]
    candidates = [
        np.column_stack((approach, sign * across, np.cross(approach, sign * across)))
        for sign in (1.0, -1.0)
    ]
    return max(candidates, key=lambda rotation: np.trace(current.T @ rotation))


def run(api, command, args):
    stages = []
    try:
        if command != "rim_grasp":
            raise ValueError("unknown command")
        goal, axis, clearance, lift = grasp_geometry(args)
        # Validate before touching the API, including when called outside CLI parsing.
        grasp_rotation(args.get("side", "y_minus"), args.get("tilt", 40.0), np.eye(3))
        arm = api.arm(args["arm"])

        def check_budget():
            if api.over:
                raise RuntimeError("episode ended")

        def move(name, target):
            check_budget()
            feedback = {}
            code = api.move_tcp(arm, target.copy(), feedback)
            stages.append(dict(feedback, stage=name))
            if code != 0 or feedback.get("plan_ok") is False:
                raise RuntimeError(feedback.get("plan_fail_reason") or "motion failed")
            reached = np.asarray(arm.tcp())
            if np.linalg.norm(reached[:3, 3] - target[:3, 3]) > 0.008:
                raise RuntimeError("TCP did not reach requested position")
            if np.linalg.norm(reached[:3, :3] - target[:3, :3]) > 0.15:
                raise RuntimeError("TCP did not reach requested orientation")
            check_budget()

        target = arm.tcp().copy()
        rotation = grasp_rotation(
            args.get("side", "y_minus"), args.get("tilt", 40.0), target[:3, :3]
        )
        # Raise before turning or translating laterally near a surface.
        safe_z = max(float(target[2, 3]), float(goal[2] + clearance))
        if target[2, 3] < safe_z - 0.001:
            target[2, 3] = safe_z
            move("raise", target)
        target[:3, :3] = rotation
        move("orient", target)
        # Enter along the approach axis, keeping the wrist outside the edge.
        target[:3, 3] = goal - rotation[:, 0] * (clearance / -rotation[2, 0])
        move("approach", target)
        api.set_gripper(arm, 1.0)
        check_budget()
        target[:3, 3] = goal
        move("descend", target)
        api.set_gripper(arm, 0.0)
        check_budget()
        target[:3, 3] = goal + [0, 0, lift]
        move("lift", target)
        return {
            "plan_ok": True,
            "plan_fail_reason": None,
            "stages": stages,
            "grasp_point_world": goal.tolist(),
            "grasp_verified": False,
            "effective_lift_m": lift,
            "tilt_deg": float(args.get("tilt", 40.0)),
            "reached_tcp": {"pos": arm.tcp()[:3, 3].tolist()},
            "plan_detail": "Motion completed; retention must be checked in the observation.",
        }, 0
    except Exception as exc:
        return {
            "plan_ok": False,
            "plan_fail_reason": "rim_grasp_failed",
            "plan_detail": str(exc),
            "stages": stages,
            "grasp_verified": False,
        }, 2
