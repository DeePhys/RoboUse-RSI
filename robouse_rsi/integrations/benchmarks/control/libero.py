# Copyright 2026 The RPent Authors. Apache-2.0.
# Adapted from robots/libero/tools.py at 0e406bb96d670d0c18a4cea9a6ea047119661d19.
# RoboUse-RSI owns environment lifecycle, capability registration and action receipts.
"""LIBERO OSC position/orientation servo primitives; no planner or service imports."""

from dataclasses import dataclass

import numpy as np


@dataclass
class PrimitiveResult:
    data: dict


def _normalize_xyz(xyz):
    value = np.asarray(xyz, dtype=float)
    if value.shape != (3,) or not np.isfinite(value).all():
        raise ValueError("xyz must contain three finite values")
    return value.tolist()


class LiberoPrimitives:
    def __init__(self, environment):
        self.env = environment
        self.refresh()

    def refresh(self):
        state = self.env.observation["states"]
        self._last_obs_eef_pos = np.asarray(state[:3], dtype=np.float32)
        self._last_obs_gripper = float(np.abs(state[6:8]).sum())

    def _step_env(self, action):
        if not (self.env.terminated or self.env.truncated):
            self.env.step(action)
            self.refresh()

    def move_to(
        self,
        xyz,
        *,
        max_steps=80,
        gripper=-1.0,
        step_clip=0.025,
        tol=0.012,
        action_scale=0.05,
        target_yaw=None,
        yaw_step_clip=0.1,
        yaw_tol=0.02,
    ):
        """Scripted EEF servo to a world-frame XYZ target via the OSC controller. Holds orientation unless target_yaw is supplied; then both position and yaw must converge. Use rotate_pitch or move_pose for pitch changes. gripper: -1 = open, +1 = close. NEVER command a single move_to with |Δxy| > 0.30 — OSC flips IK and the run corrupts; split long traversal into 2-3 mid waypoints at carry z.

        Args:
            xyz: World-frame target [x, y, z] in meters
            gripper: Gripper command: -1 open, +1 close (default -1)
            tol: Position tolerance, m (default 0.012)
            step_clip: Per-step Δxyz cap before action_scale, m (default 0.025)
            max_steps: Step budget (default 80)
            action_scale: OSC action scale (default 0.05)
            target_yaw: Optional world-frame yaw target in radians
            yaw_step_clip: Per-step yaw clip, rad (default 0.10)
            yaw_tol: Positive finite yaw tolerance, rad (default 0.02)
        """
        if not np.isfinite(yaw_tol) or yaw_tol <= 0:
            raise ValueError("yaw_tol must be finite and greater than zero")

        def yaw_error() -> float | PrimitiveResult:
            from scipy.spatial.transform import Rotation as _R

            q = self.env.raw_obs()["robot0_eef_quat"]
            matrix = _R.from_quat(q).as_matrix()
            if np.hypot(matrix[0, 0], matrix[1, 0]) < 1e-06:
                return PrimitiveResult(
                    data={
                        "error": "Cannot control yaw: EEF local X axis is nearly vertical (horizontal projection < 1e-6). Reorient the EEF before retrying.",
                        "name": "move_to",
                    }
                )
            yaw = float(np.arctan2(matrix[1, 0], matrix[0, 0]))
            return (float(target_yaw) - yaw + np.pi) % (2 * np.pi) - np.pi

        target = np.asarray(_normalize_xyz(xyz), dtype=np.float32)
        traj = []
        for step in range(max_steps):
            cur = self._last_obs_eef_pos
            diff = target - cur
            dist = float(np.linalg.norm(diff))
            traj.append(
                {
                    "step": step,
                    "eef_pos": [round(float(x), 4) for x in cur],
                    "dist_to_target_m": round(dist, 4),
                }
            )
            err = yaw_error() if target_yaw is not None else 0.0
            if isinstance(err, PrimitiveResult):
                return err
            if dist < tol and abs(err) < yaw_tol:
                break
            step_dxyz = np.clip(diff, -step_clip, step_clip)
            action = np.zeros(7, dtype=np.float32)
            action[:3] = step_dxyz / action_scale
            action[:3] = np.clip(action[:3], -1.0, 1.0)
            if target_yaw is not None:
                step_dyaw = float(np.clip(err, -yaw_step_clip, yaw_step_clip))
                action[5] = float(np.clip(step_dyaw / 0.1, -1.0, 1.0))
            action[6] = gripper
            self._step_env(action)
            if self.env.terminated or self.env.truncated:
                break
        final = self._last_obs_eef_pos
        result = PrimitiveResult(
            data={
                "name": "move_to",
                "target_xyz": [float(x) for x in target],
                "final_eef_pos": [round(float(x), 4) for x in final],
                "final_dist_m": round(float(np.linalg.norm(target - final)), 4),
                "steps_used": len(traj),
                "max_steps": max_steps,
                "terminated": self.env.terminated,
                "truncated": self.env.truncated,
            }
        )
        if target_yaw is not None:
            err = yaw_error()
            if isinstance(err, PrimitiveResult):
                return err
            result.data["final_yaw_error_rad"] = round(float(err), 4)
        return result

    def rotate_wrist(
        self,
        *,
        target_yaw=None,
        delta_yaw=None,
        gripper=1.0,
        max_steps=40,
        tol=0.02,
        step_clip=0.1,
        pos_tol=0.03,
    ):
        """Rotate the wrist around the world Z-axis. Provide either target_yaw (absolute) or delta_yaw (relative). Holds xyz fixed by servoing back to the entry pose; the result carries converged, position_hold_ok, and max_pos_drift_m.

        Args:
            target_yaw: Absolute world-frame yaw target, rad
            delta_yaw: Relative yaw delta, rad
            gripper: Gripper command held during rotation (default +1)
            max_steps: Step budget (default 40)
            tol: Yaw tolerance, rad (default 0.02)
            step_clip: Per-step yaw clip, rad (default 0.10)
            pos_tol: Position-hold tolerance on max xyz drift, m (default 0.03)
        """
        from scipy.spatial.transform import Rotation as _R

        action_scale = 0.05
        rot_scale = 0.5

        def _yaw_of(quat_xyzw):
            q = quat_xyzw
            rot = _R.from_quat([q[0], q[1], q[2], q[3]])
            R = rot.as_matrix()
            return float(np.arctan2(R[1, 0], R[0, 0]))

        raw = self.env.raw_obs()
        cur_quat = raw["robot0_eef_quat"]
        start_yaw = _yaw_of(cur_quat)
        if target_yaw is None and delta_yaw is None:
            return PrimitiveResult(
                data={"error": "need target_yaw or delta_yaw", "name": "rotate_wrist"}
            )
        if target_yaw is None:
            target_yaw = start_yaw + float(delta_yaw)
        hold_xyz = np.array(self._last_obs_eef_pos, dtype=np.float32, copy=True)
        max_drift = 0.0

        def _record_drift() -> None:
            nonlocal max_drift
            drift = float(np.linalg.norm(self._last_obs_eef_pos - hold_xyz))
            if drift > max_drift:
                max_drift = drift

        traj = []
        for step in range(max_steps):
            _record_drift()
            raw = self.env.raw_obs()
            cur_yaw = _yaw_of(raw["robot0_eef_quat"])
            err = float(target_yaw - cur_yaw)
            err = (err + np.pi) % (2 * np.pi) - np.pi
            traj.append({"step": step, "yaw": round(cur_yaw, 4), "err": round(err, 4)})
            if abs(err) < tol:
                break
            cur_xyz = self._last_obs_eef_pos
            step_dyaw = float(np.clip(err, -step_clip, step_clip))
            action = np.zeros(7, dtype=np.float32)
            action[:3] = np.clip((hold_xyz - cur_xyz) / action_scale, -1.0, 1.0)
            action[5] = float(np.clip(step_dyaw / rot_scale, -1.0, 1.0))
            action[6] = float(gripper)
            self._step_env(action)
            if self.env.terminated or self.env.truncated:
                break
        final_yaw = _yaw_of(self.env.raw_obs()["robot0_eef_quat"])
        final_err = float((target_yaw - final_yaw + np.pi) % (2 * np.pi) - np.pi)
        _record_drift()
        max_pos_drift_m = round(max_drift, 4)
        return PrimitiveResult(
            data={
                "name": "rotate_wrist",
                "start_yaw": round(start_yaw, 4),
                "target_yaw": round(float(target_yaw), 4),
                "final_yaw": round(final_yaw, 4),
                "final_err": round(final_err, 4),
                "converged": abs(final_err) < tol,
                "max_pos_drift_m": max_pos_drift_m,
                "position_hold_ok": max_pos_drift_m <= pos_tol,
                "steps_used": len(traj),
                "terminated": self.env.terminated,
                "truncated": self.env.truncated,
            }
        )

    def rotate_pitch(
        self,
        *,
        target_pitch=None,
        delta_pitch=None,
        gripper=1.0,
        max_steps=40,
        tol=0.02,
        step_clip=0.1,
        pos_tol=0.03,
    ):
        """Tilt the gripper around the world X-axis. Provide either target_pitch (absolute) or delta_pitch (relative). Holds xyz and yaw fixed by servoing back to the entry pose; the result carries converged, position_hold_ok, and max_pos_drift_m. Use before threading the gripper into a narrow opening whose front face normal is along world ±y (e.g. microwave cavity).

        Args:
            target_pitch: Absolute world-frame pitch target, rad
            delta_pitch: Relative pitch delta, rad
            gripper: Gripper command held during rotation (default +1)
            max_steps: Step budget (default 40)
            tol: Pitch tolerance, rad (default 0.02)
            step_clip: Per-step pitch clip, rad (default 0.10)
            pos_tol: Position-hold tolerance on max xyz drift, m (default 0.03)
        """
        from scipy.spatial.transform import Rotation as _R

        action_scale = 0.05
        rot_scale = 0.5

        def _pitch_of(quat_xyzw):
            q = quat_xyzw
            R = _R.from_quat([q[0], q[1], q[2], q[3]]).as_matrix()
            return float(np.arctan2(R[1, 2], -R[2, 2]))

        def _yaw_of(quat_xyzw):
            q = quat_xyzw
            R = _R.from_quat([q[0], q[1], q[2], q[3]]).as_matrix()
            return float(np.arctan2(R[1, 0], R[0, 0]))

        raw = self.env.raw_obs()
        start_quat = raw["robot0_eef_quat"]
        start_pitch = _pitch_of(start_quat)
        if target_pitch is None and delta_pitch is None:
            return PrimitiveResult(
                data={"error": "need target_pitch or delta_pitch", "name": "rotate_pitch"}
            )
        if target_pitch is None:
            target_pitch = start_pitch + float(delta_pitch)
        start_yaw = _yaw_of(start_quat)
        hold_xyz = np.array(self._last_obs_eef_pos, dtype=np.float32, copy=True)
        max_drift = 0.0

        def _record_drift() -> None:
            nonlocal max_drift
            drift = float(np.linalg.norm(self._last_obs_eef_pos - hold_xyz))
            if drift > max_drift:
                max_drift = drift

        traj = []
        for step in range(max_steps):
            _record_drift()
            raw = self.env.raw_obs()
            cur_quat = raw["robot0_eef_quat"]
            cur_pitch = _pitch_of(cur_quat)
            err = float(target_pitch - cur_pitch)
            err = (err + np.pi) % (2 * np.pi) - np.pi
            traj.append({"step": step, "pitch": round(cur_pitch, 4), "err": round(err, 4)})
            if abs(err) < tol:
                break
            cur_xyz = self._last_obs_eef_pos
            cur_yaw = _yaw_of(cur_quat)
            yaw_err = float((start_yaw - cur_yaw + np.pi) % (2 * np.pi) - np.pi)
            step_dpitch = float(np.clip(err, -step_clip, step_clip))
            step_dyaw = float(np.clip(yaw_err, -step_clip, step_clip))
            action = np.zeros(7, dtype=np.float32)
            action[:3] = np.clip((hold_xyz - cur_xyz) / action_scale, -1.0, 1.0)
            action[3] = float(np.clip(step_dpitch / rot_scale, -1.0, 1.0))
            action[5] = float(np.clip(step_dyaw / rot_scale, -1.0, 1.0))
            action[6] = float(gripper)
            self._step_env(action)
            if self.env.terminated or self.env.truncated:
                break
        final_quat = self.env.raw_obs()["robot0_eef_quat"]
        final_pitch = _pitch_of(final_quat)
        final_err = float((target_pitch - final_pitch + np.pi) % (2 * np.pi) - np.pi)
        _record_drift()
        max_pos_drift_m = round(max_drift, 4)
        return PrimitiveResult(
            data={
                "name": "rotate_pitch",
                "start_pitch": round(start_pitch, 4),
                "target_pitch": round(float(target_pitch), 4),
                "final_pitch": round(final_pitch, 4),
                "final_err": round(final_err, 4),
                "converged": abs(final_err) < tol,
                "max_pos_drift_m": max_pos_drift_m,
                "position_hold_ok": max_pos_drift_m <= pos_tol,
                "steps_used": len(traj),
                "terminated": self.env.terminated,
                "truncated": self.env.truncated,
            }
        )

    def move_pose(
        self,
        xyz,
        *,
        target_pitch=None,
        target_yaw=None,
        gripper=-1.0,
        step_clip=0.02,
        pitch_step=0.08,
        yaw_step=0.08,
        tol=0.012,
        ori_tol=0.05,
        action_scale=0.05,
        max_steps=150,
    ):
        """Servo position AND orientation (pitch + yaw) SIMULTANEOUSLY. Unlike move_to (holds orientation) + rotate_pitch (holds xyz), this co-varies xyz and wrist tilt every env.step. Use to thread cabinet-front / low-shelf poses where a decoupled position servo drives the wrist into an IK singularity and stalls.

        Args:
            xyz: World-frame target [x, y, z] in meters
            target_pitch: Absolute pitch target, rad
            target_yaw: Absolute yaw target, rad
            gripper: Gripper command held during the move (default -1)
            step_clip: Per-step Δxyz cap, m (default 0.02)
            pitch_step: Per-step pitch clip, rad (default 0.08)
            yaw_step: Per-step yaw clip, rad (default 0.08)
            tol: Position tolerance, m (default 0.012)
            ori_tol: Orientation tolerance, rad (default 0.05)
            action_scale: OSC action scale (default 0.05)
            max_steps: Step budget (default 150)
        """
        from scipy.spatial.transform import Rotation as _R

        def _pitch_of(q):
            R = _R.from_quat([q[0], q[1], q[2], q[3]]).as_matrix()
            return float(np.arctan2(R[1, 2], -R[2, 2]))

        def _yaw_of(q):
            R = _R.from_quat([q[0], q[1], q[2], q[3]]).as_matrix()
            return float(np.arctan2(R[1, 0], R[0, 0]))

        target = np.asarray(_normalize_xyz(xyz), dtype=np.float32)
        traj = []
        step = 0
        for step in range(max_steps):
            cur = self._last_obs_eef_pos
            q = self.env.raw_obs()["robot0_eef_quat"]
            diff = target - cur
            dist = float(np.linalg.norm(diff))
            p_err = (
                0.0
                if target_pitch is None
                else float((target_pitch - _pitch_of(q) + np.pi) % (2 * np.pi) - np.pi)
            )
            y_err = (
                0.0
                if target_yaw is None
                else float((target_yaw - _yaw_of(q) + np.pi) % (2 * np.pi) - np.pi)
            )
            traj.append(
                {
                    "step": step,
                    "eef": [round(float(x), 4) for x in cur],
                    "dist": round(dist, 4),
                    "p_err": round(p_err, 3),
                }
            )
            if dist < tol and abs(p_err) < ori_tol and (abs(y_err) < ori_tol):
                break
            action = np.zeros(7, dtype=np.float32)
            sd = np.clip(diff, -step_clip, step_clip)
            action[:3] = np.clip(sd / action_scale, -1.0, 1.0)
            action[3] = float(np.clip(np.clip(p_err, -pitch_step, pitch_step) / 0.1, -1.0, 1.0))
            action[5] = float(np.clip(np.clip(y_err, -yaw_step, yaw_step) / 0.1, -1.0, 1.0))
            action[6] = float(gripper)
            self._step_env(action)
            if self.env.terminated or self.env.truncated:
                break
        final = self._last_obs_eef_pos
        fq = self.env.raw_obs()["robot0_eef_quat"]
        return PrimitiveResult(
            data={
                "name": "move_pose",
                "final_eef_pos": [round(float(x), 4) for x in final],
                "final_dist_m": round(float(np.linalg.norm(target - final)), 4),
                "final_pitch": round(_pitch_of(fq), 4),
                "steps_used": step + 1,
                "terminated": self.env.terminated,
                "truncated": self.env.truncated,
            }
        )

    def release(self, *, max_steps=20):
        """Open the gripper for up to max_steps env steps while holding EEF in place. Triggers libero termination if the matching On/In predicate is met.

        Args:
            max_steps: Step budget (default 20)
        """
        assert max_steps > 0, f"max_steps must be > 0, got {max_steps}"
        start_grip = self._last_obs_gripper
        peak_grip = start_grip
        for step in range(max_steps):
            action = np.zeros(7, dtype=np.float32)
            action[6] = -1.0
            self._step_env(action)
            peak_grip = max(peak_grip, self._last_obs_gripper)
            if self.env.terminated or self.env.truncated:
                break
        return PrimitiveResult(
            data={
                "name": "release",
                "steps_used": step + 1,
                "start_gripper_opening": round(start_grip, 4),
                "peak_gripper_opening": round(peak_grip, 4),
                "final_gripper_opening": round(self._last_obs_gripper, 4),
                "terminated": self.env.terminated,
                "truncated": self.env.truncated,
            }
        )

    def set_gripper(self, *, gripper=-1.0, steps=5):
        """Hold the current EEF pose and drive the gripper command for `steps` env steps. Use to firm up a grip mid-carry.

        Args:
            gripper: Gripper command: -1 open, +1 close (default -1)
            steps: Number of env steps (default 5)
        """
        g = float(gripper)
        n = int(steps)
        for _ in range(n):
            action = np.zeros(7, dtype=np.float32)
            action[6] = g
            self._step_env(action)
            if self.env.terminated or self.env.truncated:
                break
        return PrimitiveResult(
            data={
                "name": "set_gripper",
                "gripper": g,
                "steps": n,
                "terminated": self.env.terminated,
                "truncated": self.env.truncated,
            }
        )
