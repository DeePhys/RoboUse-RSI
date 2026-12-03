# Copyright 2026 The RPent Authors. Licensed under Apache-2.0 (see LICENSE).
# Adapted from RLinf/RPent robots/robocasa's environment, motion and geometry
# functions. RoboUse-RSI owns the session, tool dispatch, recording, and scoring.
"""Arm, gripper, and mobile-base control primitives for HarnessVLA."""

from __future__ import annotations

from typing import Annotated

import numpy as np
from pydantic import Field

from . import ToolResult

OSC_POS_SCALE = 0.05  # action 1.0 -> 0.05 m target delta

OSC_ROT_SCALE = 0.5  # action 1.0 -> 0.5 rad


class Motion:
    def __init__(self, environment):
        self.env = environment
        self._pos_jac = self._fwd_offset = None
        self._recording = False
        self._check_cancelled = None
        self._vla_desync = True

    def _zero(self, base_mode=-1.0):
        a = np.zeros(12)
        a[11] = base_mode
        return a

    def _hold_gripper_val(self, g):
        # +1 close/hold, -1 open
        return float(np.clip(g, -1, 1))

    def _resolve_grip(self, gripper, target_q):
        """Hold the starting finger width unless a numeric command overrides it.

        Positive commands close the fingers continuously, so holding with +1
        can crush or eject a carried object. Width feedback avoids that squeeze.
        """
        if isinstance(gripper, str) or gripper is None:
            cur = float(self.env.gripper_qpos[0])
            return float(np.clip(60.0 * (cur - target_q), -1.0, 1.0))  # +a[6] closes (qpos↓)
        return self._hold_gripper_val(gripper)

    def _step_arm(self, dpos=(0, 0, 0), drot=(0, 0, 0), gripper=-1.0, n=1):
        a = self._zero(base_mode=-1.0)
        a[0:3] = np.clip(np.asarray(dpos) / OSC_POS_SCALE, -1, 1)
        a[3:6] = np.clip(np.asarray(drot) / OSC_ROT_SCALE, -1, 1)
        a[6] = self._hold_gripper_val(gripper)
        for _ in range(n):
            if self._check_cancelled is not None:
                self._check_cancelled()
            self.env.step(a)
            if self._recording:
                self.record_frame()
        return self.env.eef_pos

    def _calibrate_pos_jacobian(self, gripper=-1.0):
        """Probe 3 unit arm-xyz actions, measure world dpos -> 3x3 jacobian J s.t.
        world_dpos ~= J @ action_xyz. move_to inverts J to map desired world delta."""
        cols = []
        for axis in range(3):
            p0 = self.env.eef_pos.copy()
            a = self._zero()
            a[axis] = 0.4
            a[6] = gripper
            for _ in range(3):
                if self._check_cancelled is not None:
                    self._check_cancelled()
                self.env.step(a)
                if self._recording:
                    self.record_frame()
            d = (self.env.eef_pos - p0) / (0.4 * 3)  # world dpos per unit action
            cols.append(d)
            # settle back is not needed (closed-loop re-reads); keep going
        self._pos_jac = np.stack(cols, axis=1)  # 3x3: world_dpos = J @ a_xyz
        return self._pos_jac

    def move_to(
        self,
        xyz: Annotated[list[float], Field(min_length=3, max_length=3)],
        gripper: float | str = "hold",
        step_clip: float = 0.02,
        max_steps: int = 200,
        tol: float = 0.012,
    ) -> ToolResult:
        """Scripted EEF servo to a world-frame XYZ target via the OSC controller. Holds pitch/yaw orientation (use rotate_pitch to reorient). gripper='hold' (DEFAULT) maintains current finger width — carry-safe without crushing small objects. Pass +1 to close, -1 to open. NEVER command a single move_to with |dxyz| > 0.30 — OSC flips IK; split long traversal into 2-3 mid waypoints at carry z.

        Args:
            xyz: World-frame target [x, y, z] in meters
            gripper: Gripper: +1 close, -1 open, or 'hold' to maintain current finger width (default 'hold')
            step_clip: Per-step dxyz cap, m (default 0.02)
            max_steps: Step budget (default 200)
            tol: Position tolerance, m (default 0.012)
        """
        self._vla_desync = True
        target = np.asarray(xyz, dtype=np.float64)
        target_q = float(self.env.gripper_qpos[0])  # finger width to hold
        if self._pos_jac is None:
            self._calibrate_pos_jacobian(gripper=self._resolve_grip(gripper, target_q))
        Jinv = np.linalg.pinv(self._pos_jac)
        for i in range(max_steps):
            cur = self.env.eef_pos
            err = target - cur
            dist = float(np.linalg.norm(err))
            if dist < tol:
                return ToolResult(
                    data={
                        "ok": True,
                        "steps": i,
                        "final_dist": dist,
                        "eef": cur.tolist(),
                        "gripper_qpos": round(float(self.env.gripper_qpos[0]), 4),
                    }
                )
            step_world = err if dist <= step_clip else err / dist * step_clip
            a_xyz = np.clip(Jinv @ step_world, -1, 1)
            a = self._zero()
            a[0:3] = a_xyz
            a[6] = self._resolve_grip(gripper, target_q)
            if self._check_cancelled is not None:
                self._check_cancelled()
            self.env.step(a)
            if self._recording:
                self.record_frame()
        cur = self.env.eef_pos
        return ToolResult(
            data={
                "ok": False,
                "steps": max_steps,
                "final_dist": float(np.linalg.norm(target - cur)),
                "eef": cur.tolist(),
                "gripper_qpos": round(float(self.env.gripper_qpos[0]), 4),
            }
        )

    def move_delta(
        self,
        dxyz: Annotated[list[float], Field(min_length=3, max_length=3)],
        gripper: float | str = "hold",
        step_clip: float = 0.02,
        max_steps: int = 80,
    ) -> ToolResult:
        """Relative EEF displacement from the current position. Computes target = current_eef + dxyz and delegates to move_to. Use for small adjustments (micro-align for grasp, approach). gripper='hold' (DEFAULT) maintains current finger width.

        Args:
            dxyz: Relative displacement [dx, dy, dz] in meters
            gripper: Gripper: +1 close, -1 open, or 'hold' (default 'hold')
            step_clip: Per-step dxyz cap, m (default 0.02)
            max_steps: Step budget (default 80)
        """
        self._vla_desync = True
        return self.move_to(self.env.eef_pos + np.asarray(dxyz), gripper, step_clip, max_steps)

    def rotate_pitch(
        self, target_pitch: float = 0.6, gripper: float = 1, n: int = 12
    ) -> ToolResult:
        """Tilt the wrist forward (axis-angle about the control X-axis). This pitches the gripper down/up. Holds xyz fixed. Use before threading the gripper into a narrow opening whose front face normal is along world +/-y.

        Args:
            target_pitch: Absolute pitch target, radians (clamped +/-1.5; default 0.6)
            gripper: Gripper command held during rotation (default +1)
            n: Number of env steps for the rotation (default 12)
        """
        self._vla_desync = True
        per = float(np.clip(target_pitch, -1.5, 1.5)) / n
        for _ in range(n):
            self._step_arm(drot=(per, 0, 0), gripper=gripper, n=1)
        return ToolResult(data={"ok": True, "eef": self.env.eef_pos.tolist()})

    def set_gripper(self, gripper: float = 1, steps: int = 10) -> ToolResult:
        """Hold the current EEF pose and drive the gripper command for `steps` env steps. Use to firm up a grip mid-carry or to actively open/close the gripper.

        Args:
            gripper: Gripper command: +1 close, -1 open (default +1)
            steps: Number of env steps to hold (default 10)
        """
        self._vla_desync = True
        g = self._hold_gripper_val(gripper)
        a = self._zero()
        a[6] = g
        for _ in range(steps):
            if self._check_cancelled is not None:
                self._check_cancelled()
            self.env.step(a)
            if self._recording:
                self.record_frame()
        return ToolResult(data={"ok": True, "gripper_qpos": self.env.gripper_qpos.tolist()})

    def release(self, steps: int = 10) -> ToolResult:
        """Open the gripper for `steps` env steps while holding EEF in place. Delegates to set_gripper(-1.0, steps=steps). Use to drop a grasped object.

        Args:
            steps: Number of env steps (default 10)
        """
        return self.set_gripper(-1.0, steps=steps)

    def scripted_grasp(
        self,
        xyz: Annotated[list[float], Field(min_length=3, max_length=3)],
        approach_z: float = 0.1,
        grasp_z_offset: float = 0.0,
        step_clip: float = 0.02,
    ) -> ToolResult:
        """Coarse scripted grasp sequence: open -> hover above target -> descend -> close -> lift. A fallback when the VLA closed-loop grasp is unavailable. For hard objects prefer rldx_arm. approach_z and grasp_z_offset are RELATIVE offsets from the target xyz.

        Args:
            xyz: World-frame grasp target [x, y, z] in meters
            approach_z: Z offset above target before descent, m (default 0.10)
            grasp_z_offset: Z offset at grasp point (default 0.0; negative = below target)
            step_clip: Per-step dxyz cap during descent, m (default 0.02)
        """
        target = np.asarray(xyz, dtype=np.float64)
        self.set_gripper(-1.0, steps=4)
        result = self.move_to(target + [0, 0, approach_z], gripper=-1.0, step_clip=step_clip)
        if not result.data["ok"]:
            return ToolResult(data={**result.data, "stage": "approach"})
        result = self.move_to(
            target + [0, 0, grasp_z_offset], gripper=-1.0, step_clip=0.012, tol=0.01
        )
        if not result.data["ok"]:
            return ToolResult(data={**result.data, "stage": "descent"})
        self.set_gripper(+1.0, steps=14)
        result = self.move_to(target + [0, 0, approach_z + 0.05], gripper="hold", step_clip=0.015)
        if not result.data["ok"]:
            return ToolResult(data={**result.data, "stage": "lift"})
        return ToolResult(
            data={
                "ok": True,
                "gripper_qpos": self.env.gripper_qpos.tolist(),
                "eef": self.env.eef_pos.tolist(),
            }
        )

    def _base_pose(self):
        o = self.env.current_raw_obs
        return (
            np.asarray(o["robot0_base_pos"], dtype=np.float64),
            np.asarray(o["robot0_base_quat"], dtype=np.float64),
        )

    def move_base(
        self,
        forward: float = 0,
        lateral: float = 0,
        turn: float = 0,
        steps: int = 10,
        gripper: float | str = "hold",
    ) -> ToolResult:
        """Raw base velocity commands in the robot's LOCAL frame. +forward = drive forward, +lateral = strafe right, +turn = rotate CCW (yaw). All values clamped [-1, 1]. Use move_base for fine base adjustments near a target; use navigate_to for long-range navigation. gripper='hold' (DEFAULT) maintains finger width while driving.

        Args:
            forward: Forward velocity, [-1, 1] (default 0)
            lateral: Lateral / strafe velocity, [-1, 1] (default 0)
            turn: Yaw rotation velocity, [-1, 1] (default 0)
            steps: Number of env steps (default 10)
            gripper: Gripper while driving: +1 close, -1 open, or 'hold' (default 'hold')
        """
        self._vla_desync = True
        target_q = float(self.env.gripper_qpos[0])
        a = self._zero(base_mode=1.0)
        a[7:10] = [
            np.clip(forward, -1, 1),
            np.clip(lateral, -1, 1),
            np.clip(turn, -1, 1),
        ]
        bp0, _ = self._base_pose()
        for _ in range(steps):
            a[6] = self._resolve_grip(gripper, target_q)
            if self._check_cancelled is not None:
                self._check_cancelled()
            self.env.step(a)
            if self._recording:
                self.record_frame()
        bp1, _ = self._base_pose()
        return ToolResult(
            data={
                "ok": True,
                "base_moved": (bp1 - bp0).tolist(),
                "base_pos": bp1.tolist(),
            }
        )

    def _yaw(self):
        from scipy.spatial.transform import Rotation as R

        return float(
            R.from_quat(np.asarray(self.env.current_raw_obs["robot0_base_quat"])).as_euler("xyz")[2]
        )

    def _calibrate_forward(self, gripper=1.0):
        """Drive forward briefly, measure the WORLD direction the base actually goes,
        so navigate_to can steer regardless of the base->world frame offset."""
        p0, _ = self._base_pose()
        y0 = self._yaw()
        a = self._zero(base_mode=1.0)
        a[6] = self._hold_gripper_val(gripper)
        a[7] = 1.0
        for _ in range(6):
            if self._check_cancelled is not None:
                self._check_cancelled()
            self.env.step(a)
            if self._recording:
                self.record_frame()
        p1, _ = self._base_pose()
        disp = (p1 - p0)[:2]
        if np.linalg.norm(disp) > 0.005:
            self._fwd_offset = np.arctan2(disp[1], disp[0]) - y0
        else:
            self._fwd_offset = 0.0
        return self._fwd_offset

    def navigate_to(
        self,
        xy: Annotated[list[float], Field(min_length=2, max_length=2)],
        tol: float = 0.2,
        max_steps: int = 300,
        gripper: float | str = "hold",
    ) -> ToolResult:
        """Drive the mobile base toward a WORLD (x, y) target. Online-calibrates the base forward-heading, then turns to face + drives forward closed-loop. Holds the arm in place. gripper='hold' (DEFAULT) maintains current finger width while driving (carry-safe). Use tol = expected approach distance + object radius.

        Args:
            xy: World-frame target [x, y] in meters (z ignored if provided)
            tol: Distance threshold to stop, m (default 0.20)
            max_steps: Step budget (default 300)
            gripper: Gripper while driving: +1 close, -1 open, or 'hold' (default 'hold')
        """
        self._vla_desync = True
        target = np.asarray(xy[:2], dtype=np.float64)
        target_q = float(self.env.gripper_qpos[0])
        if self._fwd_offset is None:
            self._calibrate_forward(self._resolve_grip(gripper, target_q))
        start = self._base_pose()[0][:2].copy()
        for i in range(max_steps):
            bp, _ = self._base_pose()
            to = target - bp[:2]
            dist = float(np.linalg.norm(to))
            if dist < tol:
                self._pos_jac = None  # base moved -> recalibrate arm
                moved = float(np.linalg.norm(bp[:2] - start))
                return ToolResult(
                    data={
                        "ok": True,
                        "steps": i,
                        "final_dist": dist,
                        "moved": moved,
                        "start_pos": start.tolist(),
                        "base_pos": bp.tolist(),
                    }
                )
            world_dir = np.arctan2(to[1], to[0])
            cur_forward = self._yaw() + self._fwd_offset
            dyaw = (world_dir - cur_forward + np.pi) % (2 * np.pi) - np.pi
            a = self._zero(base_mode=1.0)
            a[6] = self._resolve_grip(gripper, target_q)
            if abs(dyaw) > 0.30:  # turn to face the target
                a[9] = float(np.sign(dyaw))
            else:  # drive forward + small steer
                a[7] = 1.0
                a[9] = float(np.clip(dyaw * 1.5, -0.4, 0.4))
            if self._check_cancelled is not None:
                self._check_cancelled()
            self.env.step(a)
            if self._recording:
                self.record_frame()
        bp, _ = self._base_pose()
        self._pos_jac = None
        moved = float(np.linalg.norm(bp[:2] - start))
        # stuck = ran out of steps having barely moved (rammed a fixture, no path-planning)
        return ToolResult(
            data={
                "ok": False,
                "steps": max_steps,
                "final_dist": float(np.linalg.norm(target - bp[:2])),
                "moved": moved,
                "stuck": moved < 0.12,
                "start_pos": start.tolist(),
                "base_pos": bp.tolist(),
            }
        )
