# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Inject the official RoboDojo Cartesian planner into the EEF component."""
from __future__ import annotations

import copy
from typing import Any

from openrsi.core.roboprobe import InfrastructureFailure


def _planner(task_env: Any):
    manager = getattr(task_env, "robot_manager", None)
    if manager is None:
        raise InfrastructureFailure(
            "Inspect EEF requires RoboDojo robot_manager and its Cartesian planner"
        )

    def plan(*, arm: str, target_pose):
        robot = manager.get_robot_by_arm_name(f"{arm}_arm")
        planner = manager.planner.get(robot.robot_name)
        if planner is None:
            return {"status": "Unavailable"}
        env_idx = int(getattr(task_env, "env_idx", 0))
        current = manager.get_joint(robot, env_idx_list=[env_idx])[env_idx]
        return planner.plan_path(
            current,
            target_pose,
            real_robot_pose=copy.deepcopy(robot.entity_origin_pose),
        )

    return plan


