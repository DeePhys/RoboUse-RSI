# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0. See LICENSE.
# Adapted from robots/robodojo/agent_support.py at commit
# 0e406bb96d670d0c18a4cea9a6ea047119661d19.
# Changes: tool registration moved to runtime; returns the RoboUse-RSI ToolOutcome.
from __future__ import annotations

import numpy as np
from scipy.spatial.transform import Rotation


def _find_robot(env, arm: str):
    for robot in env.robot_manager.robot_list:
        if robot.type != "target":
            continue
        if str(robot.arm_name).split("_")[0] == arm:
            return robot
    return None


def _solve_ik_position(env, arm: str, xyz: list) -> dict:
    """Position-only IK for scripted motion.

    The fixed-orientation full-pose IK diverges on lateral targets at low z
    (the exact pose is often unreachable/singular, and CuRobo converges to a
    wrong solution that makes the arm swing). Try several candidate
    orientations and return the reachable solution with the smallest joint
    displacement from the current pose.
    """
    robot = _find_robot(env, arm)
    if robot is None:
        return {"status": "Fail", "error": f"robot for arm {arm!r} not found"}
    obs = env.get_obs()
    ee_pose = np.asarray(obs["state"][f"{arm}_ee_pose"], dtype=np.float64)
    current_q = np.asarray(ee_pose[3:7], dtype=np.float64)
    current_joints = np.asarray(
        env.robot_manager.get_joint(robot, env_idx_list=[0])[0], dtype=np.float64
    )
    if len(xyz) != 3:
        return {"status": "Fail", "error": "xyz must have 3 values"}
    candidates = [current_q.copy()]
    candidates.append(np.array([0.7071067811865476, 0.0, 0.0, 0.7071067811865476]))
    current_rotation = Rotation.from_quat([current_q[1], current_q[2], current_q[3], current_q[0]])
    for axis in ((1, 0, 0), (0, 1, 0)):
        for degrees in (-25.0, 25.0):
            offset_rotation = Rotation.from_rotvec(
                np.deg2rad(degrees) * np.asarray(axis, dtype=np.float64)
            )
            q = (offset_rotation * current_rotation).as_quat()
            candidates.append(np.array([q[3], q[0], q[1], q[2]], dtype=np.float64))
    best = None
    for q in candidates:
        pose = [float(v) for v in xyz] + [float(v) for v in q]
        try:
            solution = env.robot_manager.solve_ik(target_pose=pose, env_idx=0, robot=robot)
        except Exception:
            continue
        if solution.get("status") != "Success":
            continue
        joints = np.asarray(solution["joint_value"], dtype=np.float64)
        displacement = float(np.abs(joints - current_joints).sum())
        if best is None or displacement < best[0]:
            best = (displacement, joints)
    if best is None:
        return {"status": "Fail", "error": "no IK solution across candidate orientations"}
    return {
        "status": "Success",
        "arm": arm,
        "joint_value": [float(v) for v in best[1]],
        "joint_displacement": round(best[0], 4),
    }
