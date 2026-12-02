"""Reconstruct the public HexaShell EpisodeAPI over native RoboDojo.

The released perception and motion tools are imported without modification.
Only RGB, camera calibration and robot proprioception cross the tool boundary.
This is an independently implemented executor, not the unpublished server.
"""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image

from robouse_rsi.config.joint_motion import JointMotionSettings
from robouse_rsi.robotics.motion.shell_motion import geometry, motion
from robouse_rsi.robotics.motion.shell_motion.core import (
    TCP_OFFSET_M,
    WORKSPACE,
    BadRequest,
    NoDepth,
)

CAMERAS = {"cam_head": "head", "cam_left_wrist": "wrist_l", "cam_right_wrist": "wrist_r"}


def renderer_intrinsics(camera):
    """Pinhole calibration for the actual square-pixel RTX render product.

    RoboDojo config sets independent USD apertures, but RTX uses image aspect
    ratio. Camera.get_intrinsics_matrix() reads the inconsistent vertical USD
    aperture and yields fy=336 for the head image whose rendered fy is 288.
    Match RoboDojo CameraManager.get_camera_intrinsics using live horizontal
    parameters; synthetic RGB markers verify sub-pixel projection accuracy.
    """
    width, height = camera.get_resolution()
    focal = width * camera.get_focal_length() / camera.get_horizontal_aperture()
    if not np.isfinite(focal) or focal <= 0:
        raise ValueError("Invalid pinhole camera calibration")
    return np.array([[focal, 0.0, width / 2], [0.0, focal, height / 2], [0.0, 0.0, 1.0]])


def plain(value):
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return value


def write_json(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(plain(value), ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


class Arm:
    def __init__(self, manager, robot, tag):
        self._manager, self._robot, self.tag = manager, robot, tag
        self.home_joints = self.joints().copy()
        self.joint_target = self.home_joints.copy()
        self.gripper_target = 1.0
        # The upstream end link has x along the fingers, same as HexaShell.
        self.tcp_to_ee = np.eye(4)
        self.tcp_to_ee[0, 3] = -TCP_OFFSET_M

    def ee(self):
        return geometry.pose_to_matrix(self._manager.get_real_endpose(self._robot)[0])

    def tcp(self):
        return self.ee() @ np.linalg.inv(self.tcp_to_ee)

    def joints(self):
        return np.asarray(self._manager.get_joint(self._robot)[0], float)

    def gripper(self):
        return self.gripper_target


class EpisodeAPI:
    geometry = geometry
    motion = motion

    def __init__(self, env, output, *, motion_settings=None):
        self.motion_settings = (
            motion_settings if motion_settings is not None else JointMotionSettings()
        )
        self._env = env
        self._output = Path(output)
        robots = [
            r for r in env.robot_manager.robot_list if getattr(r, "type", "target") == "target"
        ]
        if len(robots) != 2:
            raise ValueError("Expected exactly two target X5 arms")
        self.arms = {
            tag: Arm(env.robot_manager, robot, tag) for tag, robot in zip(("left", "right"), robots)
        }
        self.commands_used = 0
        self.stop_reason = None
        self.read_only = False
        self.deadline = None
        self._cached_obs = None
        from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec

        self.codec = RoboDojoCodec()

    def close(self):
        pass

    @property
    def step(self):
        return int(self._env.take_action_cnt[0])

    @property
    def over(self):
        return self.stop_reason is not None or self._env.is_episode_end()

    def arm(self, tag):
        if tag not in self.arms:
            raise BadRequest(f"Unknown arm {tag}")
        return self.arms[tag]

    def planner(self, tag):
        return self._env.robot_manager.ik_solver[self.arm(tag)._robot.robot_name]

    def robot_base_pose(self, tag):
        return list(self.arm(tag)._robot.entity_origin_pose)

    def sim_time_left(self):
        return max(0, int(self._env.step_lim) - self.step) / motion.CONTROL_HZ

    def stop(self, reason):
        # Ending the harness never fabricates a native success/failure flag.
        # The shared RoboDojo codec evaluates the benchmark's predicates.
        if self.read_only:
            raise BadRequest("Read-only tools cannot end the episode")
        self.stop_reason = reason

    def observe(self):
        if self._cached_obs is not None:
            return self._cached_obs
        from scipy.spatial.transform import Rotation

        from robouse_rsi.integrations.benchmarks.camera_readiness import blank_cameras

        for _ in range(31):
            obs = self._env.get_obs()
            if not blank_cameras({0: obs}):
                break
        else:
            raise RuntimeError("RGB remained blank during render-only retries")
        result = {"png": {}, "cameras": {}, "depth": NoDepth()}
        manager = self._env.camera_manager
        origin = self._env.robot_manager.scene.env_origins[0].detach().cpu().numpy()
        for name, short in CAMERAS.items():
            camera = manager.cameras[0][manager.camera_names[0].index(name)]
            pos, quat = camera.get_world_pose(camera_axes="usd")
            T = np.eye(4)
            # USD camera: +X right, +Y up, -Z forward. Tools expect OpenCV.
            T[:3, :3] = Rotation.from_quat(np.asarray(quat)[[1, 2, 3, 0]]).as_matrix() @ np.diag(
                [1.0, -1.0, -1.0]
            )
            T[:3, 3] = np.asarray(pos) - origin
            rgb = np.asarray(obs["vision"][name]["color"], dtype=np.uint8)
            K = renderer_intrinsics(camera)
            if list(camera.get_resolution()) != [rgb.shape[1], rgb.shape[0]]:
                raise RuntimeError("Camera calibration / image resolution mismatch")
            buffer = io.BytesIO()
            Image.fromarray(rgb[:, :, :3]).save(buffer, format="PNG")
            calibration = {
                "intrinsics": K.tolist(),
                "extrinsics_world": T.tolist(),
                "size": [rgb.shape[1], rgb.shape[0]],
            }
            # Public contract uses short names; frozen tools use native names.
            for key in (name, short):
                result["png"][key] = buffer.getvalue()
                result["cameras"][key] = calibration
        self._cached_obs = result
        return result

    def state(self):
        value = {
            "step": self.step,
            "sim_time_s": self.step / motion.CONTROL_HZ,
            "sim_time_left_s": self.sim_time_left(),
            "budget_left": 60 - self.commands_used,
            "episode_over": self.over,
            "cameras": self.observe()["cameras"],
        }
        for tag, arm in self.arms.items():
            pose = arm.tcp()
            value[tag] = {
                "tcp_pos": pose[:3, 3].tolist(),
                "tcp_quat": geometry.matrix_to_pose(pose)[3:],
                "tcp_rpy": geometry.rpy_deg(pose[:3, :3]),
                "approach_dir": pose[:3, 0].tolist(),
                "open_dir": pose[:3, 1].tolist(),
                "gripper": arm.gripper(),
                "joints": arm.joints().tolist(),
            }
        return value

    def save_observation(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        for name, short in CAMERAS.items():
            (directory / f"{short}.png").write_bytes(self.observe()["png"][name])
        write_json(directory / "state.json", self.state())

    def run(self, sequences):
        if self.read_only:
            raise BadRequest("Read-only tools cannot move the robot")
        sequences = {tag: np.asarray(seq, float) for tag, seq in sequences.items()}
        for tag, seq in sequences.items():
            if (
                seq.ndim != 2
                or seq.shape[1] != len(self.arm(tag).joints())
                or not len(seq)
                or not np.isfinite(seq).all()
            ):
                raise BadRequest("Invalid joint sequence")
        count = max((len(seq) for seq in sequences.values()), default=0)
        for index in range(count):
            if self.deadline is not None and time.monotonic() >= self.deadline:
                raise TimeoutError("HexaShell wall-time limit during robot motion")
            if self.over:
                return False
            action = {}
            for tag, arm in self.arms.items():
                if tag in sequences:
                    arm.joint_target = sequences[tag][min(index, len(sequences[tag]) - 1)].copy()
                manager = self._env.robot_manager
                action[manager.process_name(arm._robot.arm_name)] = arm.joint_target.tolist()
                action[manager.process_name(arm._robot.gripper_name)] = [float(arm.gripper_target)]
            before = self.step
            from robouse_rsi.core.types import Action, ActionChunk

            self.codec.execute(
                self._env, ActionChunk((Action("robot", "joint", action),), source="shell_tools")
            )
            if self.step - before != 1:
                raise RuntimeError("Native joint action must advance exactly one control step")
            self._cached_obs = None

            # Native termination can return from the next iteration before
            # this trajectory finishes. Persist the last dispatched step too.

        return not self.over

    def hold(self, steps):
        return (
            self.run(
                {tag: np.tile(arm.joint_target, (int(steps), 1)) for tag, arm in self.arms.items()}
            )
            if steps
            else not self.over
        )

    def set_gripper(self, arm, value):
        if self.read_only:
            raise BadRequest("Read-only tools cannot change gripper targets")
        if not np.isfinite(value) or not 0 <= value <= 1:
            raise BadRequest("Gripper opening must be in [0,1]")
        arm.gripper_target = float(value)
        return self.hold(self.motion_settings.gripper_steps)

    def _plan(self, arm, target, joints=None, start_ee=None):
        from robouse_rsi.integrations.benchmarks.control.robodojo import read_joint_limits

        limits = read_joint_limits(self._env.robot_manager, arm._robot, [0])[0].T
        return motion.plan_line(
            self.planner(arm.tag),
            arm._robot,
            arm.joints() if joints is None else joints,
            arm.ee() if start_ee is None else start_ee,
            target @ arm.tcp_to_ee,
            limits,
            settings=self.motion_settings,
        )

    def move_tcp(self, arm, target, feedback):
        target = np.asarray(target, float).copy()
        if target.shape != (4, 4) or not np.isfinite(target).all():
            raise BadRequest("Expected finite 4x4 TCP pose")
        original = target.copy()
        for i, axis in enumerate("xyz"):
            target[i, 3] = np.clip(target[i, 3], *WORKSPACE[axis])
        feedback.update(
            plan_ok=False, workspace_limited=not np.allclose(target, original), clipped=False
        )
        if self.over:
            feedback["plan_fail_reason"] = "episode_over"
            return 3
        try:
            sequence = self._plan(arm, target)
        except motion.PlanFailure as exc:
            feedback.update(plan_fail_reason=exc.reason, plan_detail=exc.detail)
            return 2
        alive = self.run({arm.tag: sequence})
        settle = 0
        while (
            alive
            and settle < self.motion_settings.settle_max_steps
            and np.max(np.abs(arm.joints() - arm.joint_target))
            > self.motion_settings.settle_tolerance
        ):
            alive = self.hold(1)
            settle += 1
        reached = arm.tcp()
        feedback.update(
            plan_ok=True,
            plan_fail_reason=None,
            settled=bool(
                np.max(np.abs(arm.joints() - arm.joint_target))
                <= self.motion_settings.settle_tolerance
            ),
            settle_steps=settle,
            error_m=float(np.linalg.norm(reached[:3, 3] - target[:3, 3])),
            error_deg=geometry.angle_between_deg(reached[:3, :3], target[:3, :3]),
            reached_tcp={
                "pos": reached[:3, 3].tolist(),
                "quat": geometry.matrix_to_pose(reached)[3:],
                "rpy": geometry.rpy_deg(reached[:3, :3]),
            },
        )
        return 0 if alive else 3

    def estimate_tcp_chain(self, arm, stages):
        joints, ee = arm.joints(), arm.ee()
        costs = []
        try:
            for label, target in stages:
                seq = self._plan(arm, target, joints, ee)
                costs.append(
                    {
                        "stage": label,
                        "action_steps": len(seq) + self.motion_settings.settle_max_steps,
                        "motion_steps": len(seq),
                        "settle_allowance": self.motion_settings.settle_max_steps,
                    }
                )
                joints, ee = seq[-1], target @ arm.tcp_to_ee
            motion_steps = sum(row["action_steps"] for row in costs)
            home_steps = (
                len(
                    motion.time_path(
                        np.stack([joints, arm.home_joints]), settings=self.motion_settings
                    )
                )
                + self.motion_settings.settle_max_steps
            )
            transfer_steps = motion_steps + 2 * self.motion_settings.gripper_steps
            return {
                "estimate_ok": True,
                "motion_action_steps": motion_steps,
                "gripper_action_steps": 2 * self.motion_settings.gripper_steps,
                "transfer_action_steps": transfer_steps,
                "home_action_steps": home_steps,
                "total_action_steps": transfer_steps + home_steps,
                "estimate_kind": "conservative_upper_bound",
                "stage_costs": costs,
                "remaining_action_steps": int(self._env.step_lim) - self.step,
            }
        except motion.PlanFailure as exc:
            return {
                "estimate_ok": False,
                "stage_costs": costs,
                "plan_fail_reason": exc.reason,
                "reason": exc.reason,
                "failed_stage": label,
                "remaining_action_steps": int(self._env.step_lim) - self.step,
            }
