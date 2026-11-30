# Adapted from RoboDojo (MIT), commit f57e1633ffed59761bc8e568cfe7530c4b33381c.
# Copyright (c) 2026 RoboDojo Contributors. See licenses/RoboDojo-MIT.txt.
"""Dispatch native controls with validation before queue acceptance."""

from copy import deepcopy

import numpy as np

from robouse_rsi.evaluation.detection.ik_continuity import IKContinuityError
from robouse_rsi.integrations.benchmarks.control.robodojo import read_joint_limits


def take_action_batch(self, actions_list, env_idx_list=None):
    if self.physx_monitor_enabled:
        self._check_physx_broken_envs()
    control_info_list = []
    active_ids = []
    # IK validation is side-effect free.  Defer the accepted baseline
    # update until the control queue accepts the complete batch so a
    # failure while constructing or queueing a command cannot make an
    # unexecuted target the continuity reference for the next action.
    pending_ik_commits = []
    pending_joint_syncs = []
    if env_idx_list is None:
        env_idx_list = list(range(self.num_envs))
    for idx, env_idx in enumerate(env_idx_list):
        action = actions_list[idx]
        self.validate_action_dict(action)
        action_type = self.get_action_type(action)
        if self.take_action_cnt[env_idx] >= self.step_lim or self.end_flag[env_idx]:
            continue

        control_info = {}
        ik_guard = getattr(self, "ik_continuity_guard", None)
        ik_candidates = {}
        direct_joint_targets = {}
        if action_type == "joint":
            for robot in self.robot_manager.robot_list:
                if robot.type != "target":
                    continue
                key_name = self.robot_manager.process_name(robot.arm_name)
                control_info[key_name] = {
                    "position": action[key_name],
                }
                if ik_guard is not None:
                    direct_joint_targets[key_name] = action[key_name]

                key_name = self.robot_manager.process_name(robot.gripper_name)
                if robot.ee_type == "gripper":
                    val = deepcopy(action[key_name][0])
                    val = np.clip(val, 0, 1)
                    if robot.gripper_move["sign"] == 1:
                        val = (
                            val * (robot.gripper_scale[1] - robot.gripper_scale[0])
                            + robot.gripper_scale[0]
                        )
                    else:
                        val = (1 - val) * (
                            robot.gripper_scale[1] - robot.gripper_scale[0]
                        ) + robot.gripper_scale[0]
                    vals = [
                        val,
                        val * robot.gripper_move["mimic"][1] + robot.gripper_move["mimic"][2],
                    ]
                    control_info[key_name] = {"position": vals}
                elif robot.ee_type == "hand":
                    control_info[key_name] = {
                        "position": action[key_name],
                    }
                else:
                    pass
        elif action_type == "ee":
            for robot in self.robot_manager.robot_list:
                if robot.type != "target":
                    continue
                name = robot.arm_name.split("_")[0]
                key_name = f"{name}_ee_pose"
                obs_name = self.robot_manager.process_name(robot.arm_name)
                target_pose = action[key_name]
                ik_result = self.robot_manager.solve_ik(
                    target_pose=target_pose,
                    env_idx=env_idx,
                    robot=robot,
                )
                if ik_guard is not None:
                    ik_candidates[obs_name] = {
                        "status": ik_result["status"],
                        "current": self.robot_manager.get_joint(robot, env_idx_list=[env_idx])[
                            env_idx
                        ],
                        "target": ik_result.get("joint_value"),
                        "joint_limits": read_joint_limits(
                            self.robot_manager, robot, env_idx_list=[env_idx]
                        )[env_idx],
                        # ARX X5 arm joints are revolute. Keep this
                        # explicit so a future prismatic arm cannot be
                        # accidentally treated as periodic.
                        "periodic": getattr(robot, "robot_name", None) == "x5",
                    }
                if ik_result["status"] == "Success":
                    control_info[obs_name] = {
                        "position": ik_result["joint_value"],
                    }

                key_name = self.robot_manager.process_name(robot.gripper_name)
                if robot.ee_type == "gripper":
                    val = deepcopy(action[key_name][0])
                    val = np.clip(val, 0, 1)
                    if robot.gripper_move["sign"] == 1:
                        val = (
                            val * (robot.gripper_scale[1] - robot.gripper_scale[0])
                            + robot.gripper_scale[0]
                        )
                    else:
                        val = (1 - val) * (
                            robot.gripper_scale[1] - robot.gripper_scale[0]
                        ) + robot.gripper_scale[0]
                    vals = [
                        val,
                        val * robot.gripper_move["mimic"][1] + robot.gripper_move["mimic"][2],
                    ]
                    control_info[key_name] = {"position": vals}
                elif robot.ee_type == "hand":
                    control_info[key_name] = {
                        "position": action[key_name],
                    }
                else:
                    pass
        if ik_guard is not None and action_type == "ee":
            try:
                checks = ik_guard.check(ik_candidates)
            except IKContinuityError as exc:
                ik_guard.record(self.take_action_cnt[env_idx] + 1, exc.checks, accepted=False)
                raise
            for check in checks:
                control_info[check["arm"]]["position"] = check["normalized_target_joints"]
            ik_attempt_step = self.take_action_cnt[env_idx] + 1
        # Only commands whose interpolation was built successfully
        # consume an environment step.  IK validation happens before
        # this point; queue insertion below is the final dispatch
        # boundary.
        control_seq = self.process_control_info(control_info, env_idx)
        control_info_list.append(control_seq)
        active_ids.append(env_idx)
        if ik_guard is not None and action_type == "joint":
            pending_joint_syncs.append((ik_guard, direct_joint_targets))
        elif ik_guard is not None and action_type == "ee":
            pending_ik_commits.append((ik_guard, ik_attempt_step, checks))

    if len(control_info_list) > 0:
        self.robot_manager.control_manager.push(active_ids, control_info_list)
        for env_idx in active_ids:
            self.take_action_cnt[env_idx] += 1
        # A successful push is the dispatch commit point.  Rejected
        # proposals were recorded above, but accepted IK targets and
        # direct-joint recovery holds become baselines only now.
        for guard, attempt_step, checks in pending_ik_commits:
            guard.record(attempt_step, checks, accepted=True)
            guard.commit(checks)
        for guard, targets in pending_joint_syncs:
            guard.sync_joint_targets(targets)
        while not self.have_empty(active_ids):
            self.step(env_idx_list=active_ids)
            if self.physx_monitor_enabled:
                self._check_physx_broken_envs()
                self._check_endpose_finite(active_ids)

    if not active_ids:
        return
    self.reward_manager.step(env_idx_list=active_ids)
    if getattr(self, "interact", False):
        if hasattr(self, "query_support_arm_traj"):
            for env_idx in active_ids:
                self.query_support_arm_traj(env_idx=env_idx)
        if hasattr(self, "check_support_arm_stable"):
            for env_idx in active_ids:
                self.check_support_arm_stable(env_idx=env_idx)
    self.is_episode_end()
