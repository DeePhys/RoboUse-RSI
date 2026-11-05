# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0. See licenses/RPent-Apache-2.0.txt.
# Adapted from robots/robodojo/tools.py at commit
# 0e406bb96d670d0c18a4cea9a6ea047119661d19.
# Changes: tool registration moved to runtime; returns the OpenRSI ToolOutcome.
"""Dual-arm motion and calibrated depth primitives for native RoboDojo."""

from __future__ import annotations

from openrsi.core.decisions import ToolOutcome


def back_project(primitives, state, row, col, camera="cam_head"):
    """Project one pixel from a camera image to a world xyz coordinate using depth + intrinsics/extrinsics. Use to localize objects.

    Args:
        row: Pixel row (0=top)
        col: Pixel col (0=left)
        camera: Camera to project from"""
    import numpy as np

    if primitives._last_obs is None:
        primitives._last_obs = primitives.env.get_obs()
    cam = primitives._last_obs.get("vision", {}).get(camera)
    if cam is None:
        payload = {"error": f"camera {camera!r} not in observation"}
        return ToolOutcome(status="completed", data=payload)
    depth = cam.get("distance_to_image_plane")
    if depth is None:
        depth = cam.get("depth")
    if depth is None:
        payload = {"error": "depth not available in observation"}
        return ToolOutcome(status="completed", data=payload)
    K = np.asarray(cam.get("intrinsic_matrix"), dtype=np.float64)
    T = np.asarray(cam.get("extrinsic_matrix"), dtype=np.float64)
    if K.shape != (3, 3) or T.shape != (4, 4):
        payload = {"error": f"calibration missing/invalid: K={K.shape} T={T.shape}"}
        return ToolOutcome(status="completed", data=payload)
    (h, w) = (int(depth.shape[0]), int(depth.shape[1]))
    if not (0 <= int(row) < h and 0 <= int(col) < w):
        payload = {"error": f"pixel out of range: row 0..{h - 1}, col 0..{w - 1}"}
        return ToolOutcome(status="completed", data=payload)
    d = float(depth[int(row), int(col)])
    if not np.isfinite(d) or d <= 0:
        payload = {"error": f"invalid depth at pixel: {d}"}
        return ToolOutcome(status="completed", data=payload)
    (fx, fy) = (float(K[0, 0]), float(K[1, 1]))
    (cx, cy) = (float(K[0, 2]), float(K[1, 2]))
    p_cam = np.array(
        [(int(col) - cx) / fx * d, -(int(row) - cy) / fy * d, -d, 1.0], dtype=np.float64
    )
    p_world = T @ p_cam
    payload = {
        "camera": camera,
        "pixel": [int(row), int(col)],
        "depth_m": round(d, 4),
        "world_xyz": [round(float(v), 4) for v in p_world[:3]],
    }
    return ToolOutcome(status="completed", data=payload)


def _arm_ee_pose_key(arm):
    return f"{arm}_ee_pose"


def _arm_ee_joint_key(arm):
    return f"{arm}_ee_joint_state"


def _refresh_obs(primitives):
    primitives._last_obs = primitives.env.get_obs()
    return primitives._last_obs


def move_to(primitives, state, xyz, arm="right", gripper=0, tol=0.01, max_steps=20):
    """Move an arm end-effector to a world xyz target (scripted motion, CuRobo IK). gripper: 1=close, -1=open, 0=keep.

    Args:
        xyz: World xyz target for the end-effector
        arm: Arm to move
        gripper: 1=close, -1=open, 0=keep current"""
    import numpy as np

    target = [float(v) for v in xyz]
    if len(target) != 3:
        payload = {"error": "xyz must have 3 values"}
        return ToolOutcome(status="completed", data=payload)
    obs = _refresh_obs(primitives)
    start_ee = obs.get("state", {}).get(_arm_ee_pose_key(arm))
    if start_ee is None:
        payload = {"error": f"{arm} ee_pose not in state"}
        return ToolOutcome(status="completed", data=payload)
    start = [float(v) for v in np.asarray(start_ee)[:3]]
    final_xyz = list(start)
    dist_to_target = float(np.linalg.norm(np.asarray(target) - np.asarray(final_xyz)))
    steps_used = 0
    reached = False
    last_error = None
    for step in range(max_steps):
        primitives._check_cancelled()
        if dist_to_target <= tol:
            reached = True
            break
        obs = _refresh_obs(primitives)
        action: dict
        ik = primitives.env.solve_ik_position(arm, target)
        if ik.get("status") == "Success":
            action = {f"{arm}_arm_joint_state": ik["joint_value"]}
            for a in ("left", "right"):
                if a == arm:
                    continue
                joints = obs.get("state", {}).get(f"{a}_arm_joint_state")
                if joints is not None:
                    action[f"{a}_arm_joint_state"] = list(np.asarray(joints, dtype=np.float64))
        else:
            last_error = ik.get("error")
            ee_pose = obs.get("state", {}).get(_arm_ee_pose_key(arm))
            if ee_pose is None:
                payload = {"error": f"{arm} ee_pose missing mid-motion"}
                return ToolOutcome(status="completed", data=payload)
            ee_pose = list(np.asarray(ee_pose, dtype=np.float64))
            ee_pose[:3] = target
            action = {_arm_ee_pose_key(arm): ee_pose}
            for a in ("left", "right"):
                if a == arm:
                    continue
                pose = obs.get("state", {}).get(_arm_ee_pose_key(a))
                if pose is not None:
                    action[_arm_ee_pose_key(a)] = list(np.asarray(pose, dtype=np.float64))
        for a in ("left", "right"):
            joint = obs.get("state", {}).get(_arm_ee_joint_key(a))
            if joint is None:
                continue
            if a == arm and gripper != 0:
                action[_arm_ee_joint_key(a)] = [0.0 if gripper > 0 else 1.0]
            else:
                action[_arm_ee_joint_key(a)] = [float(np.asarray(joint).reshape(-1)[0])]
        (obs_step, _reward, _done, info) = primitives.env.step(action)
        steps_used = step + 1
        final = obs_step.get("state", {}).get(_arm_ee_pose_key(arm))
        if final is None:
            break
        final_xyz = [float(v) for v in np.asarray(final)[:3]]
        dist_to_target = float(np.linalg.norm(np.asarray(target) - np.asarray(final_xyz)))
        if info["status"].get("step", 0) >= info["status"].get("step_limit", 1):
            break
    payload = {
        "arm": arm,
        "target_xyz": target,
        "start_xyz": start,
        "final_xyz": final_xyz,
        "dist_to_target_m": round(dist_to_target, 4),
        "steps_used": steps_used,
        "reached": reached,
        "ik_error": last_error,
    }
    return ToolOutcome(status="completed", data=payload)


def set_gripper(primitives, state, arm, gripper):
    """Open or close an arm gripper. 1=close, -1=open.

    Args:
        gripper: 1=close, -1=open"""
    import numpy as np

    obs = _refresh_obs(primitives)
    action: dict = {}
    for a in ("left", "right"):
        pose = obs.get("state", {}).get(_arm_ee_pose_key(a))
        joint = obs.get("state", {}).get(_arm_ee_joint_key(a))
        if pose is not None:
            action[_arm_ee_pose_key(a)] = list(np.asarray(pose, dtype=np.float64))
        if joint is not None:
            val = 0.0 if a == arm and gripper > 0 else 1.0
            if a != arm:
                val = float(np.asarray(joint).reshape(-1)[0])
            action[_arm_ee_joint_key(a)] = [val]
    (_obs_step, _reward, _done, info) = primitives.env.step(action)
    payload = {
        "arm": arm,
        "gripper": "closed" if gripper > 0 else "open",
        "status": {
            key: info["status"][key] for key in ("step", "step_limit") if key in info["status"]
        },
    }
    return ToolOutcome(status="completed", data=payload)


def stabilize(primitives, state, xyz, arm="right"):
    """Emergency stabilization: move an arm's open gripper to a world xyz at table height to block/stop a bottle observed rolling in the camera images.

    Args:
        xyz: World xyz to block (bottle position)"""
    target = [float(v) for v in xyz]
    target[2] = max(target[2], 0.8)
    return move_to(primitives, state, target, arm=arm, gripper=-1, tol=0.015, max_steps=20)


def place_in_bin(primitives, state, arm, bin_center_xyz, approach_z=0.95, drop_z=0.78):
    """Place a held object into the dustbin: carry above the bin mouth center, descend BELOW the rim, release, then retract. Use the bin mouth center you localized (not the near edge).

    Args:
        bin_center_xyz: Bin mouth center at approach height
        approach_z: Safe carry height above the bin (default 0.95)
        drop_z: EE z to descend to before release, BELOW the rim (default 0.78)"""
    center = [float(v) for v in bin_center_xyz]
    if len(center) != 3:
        payload = {"error": "bin_center_xyz must have 3 values"}
        return ToolOutcome(status="completed", data=payload)
    (cx, cy) = (center[0], center[1])
    phases = {
        "approach": [cx, cy, float(approach_z), +1],
        "descend": [cx, cy, float(drop_z), +1],
        "retract": [cx, cy, float(approach_z), -1],
    }
    results = {}
    for name, (tx, ty, tz, grip) in phases.items():
        m = move_to(primitives, state, [tx, ty, tz], arm=arm, gripper=grip, tol=0.015, max_steps=25)
        results[name] = {
            "target": [tx, ty, tz],
            "gripper": "hold" if grip > 0 else "open",
            "dist_to_target_m": m.data.get("dist_to_target_m"),
            "reached": m.data.get("reached"),
            "steps_used": m.data.get("steps_used"),
            "ik_error": m.data.get("ik_error"),
        }
        if not m.data.get("reached", False):
            payload = {
                "arm": arm,
                "phase": name,
                "reached": False,
                "phase_results": results,
                "error": f"move_to failed at phase {name}: {m.data.get('ik_error')}",
            }
            return ToolOutcome(status="completed", data=payload)
    g = set_gripper(primitives, state, arm, -1)
    results["release"] = {"gripper": "open", "status": g.data.get("status")}
    payload = {
        "arm": arm,
        "bin_center_xyz": [cx, cy],
        "approach_z": float(approach_z),
        "drop_z": float(drop_z),
        "phases": results,
        "released": True,
    }
    return ToolOutcome(status="completed", data=payload)
