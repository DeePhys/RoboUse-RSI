# Copyright 2026 The RPent Authors. Licensed under Apache-2.0 (see LICENSE).
# Adapted from RLinf/RPent robots/robocasa's environment, motion and geometry
# functions. RoboUse-RSI owns the session, tool dispatch, recording, and scoring.
from __future__ import annotations

import inspect
import os
import re
import sys
from dataclasses import dataclass
from typing import Annotated, Literal, Protocol

import numpy as np
from pydantic import Field


class RolloutTerminal(Exception):
    """Stop the current motion at the exact terminal control step."""


@dataclass
class ToolResult:
    data: dict


class EnvState(Protocol):
    def get(self, step: int): ...
    def load(self, name: str, *, step: int) -> np.ndarray: ...


DEFAULT_CAMS = [
    "robot0_agentview_left",
    "robot0_agentview_right",
    "robot0_eye_in_hand",
]


def _split_kwargs(split):
    """Replicate robocasa.utils.env_utils.create_env's split -> layout logic."""
    if split == "target":
        return {
            "obj_instance_split": "target",
            "layout_ids": None,
            "style_ids": None,
            "layout_and_style_ids": list(zip(range(1, 11), range(1, 11))),
        }
    if split == "pretrain":
        return {
            "obj_instance_split": "pretrain",
            "layout_ids": -2,
            "style_ids": -2,
            "layout_and_style_ids": None,
        }
    if split == "all":
        return {
            "obj_instance_split": None,
            "layout_ids": -3,
            "style_ids": -3,
            "layout_and_style_ids": None,
        }
    if split is None:
        return {
            "obj_instance_split": None,
            "layout_ids": None,
            "style_ids": None,
            "layout_and_style_ids": None,
        }
    raise ValueError('split must be {None,"all","pretrain","target"}')


CAM_ALIAS = {
    "agentview": "robot0_agentview_left",
    "agentview_left": "robot0_agentview_left",
    "agentview_right": "robot0_agentview_right",
    "wrist": "robot0_eye_in_hand",
    "eye_in_hand": "robot0_eye_in_hand",
    "robot0_eye_in_hand": "robot0_eye_in_hand",
    "robot0_agentview_left": "robot0_agentview_left",
    "robot0_agentview_right": "robot0_agentview_right",
    "navview": "mobilebase0_navview",  # base-mounted forward-down floor/nav camera
    "mobilebase0_navview": "mobilebase0_navview",
}


class TargetSimulation:
    def __init__(
        self,
        task_name,
        split="target",
        seed=0,
        camera_h=256,
        camera_w=256,
        cameras=None,
        use_camera_obs=False,
    ):
        super().__init__()
        import robocasa  # noqa: F401 — registers robocasa envs
        import robosuite
        from robosuite.controllers import load_composite_controller_config

        self.task_name = task_name
        self.split = split
        self.seed = seed
        self.cameras = list(cameras) if cameras else list(DEFAULT_CAMS)
        self.camera_h, self.camera_w = camera_h, camera_w

        controller_config = load_composite_controller_config(controller=None, robot="PandaOmron")
        env_kwargs = dict(
            env_name=task_name,
            robots="PandaOmron",
            controller_configs=controller_config,
            camera_names=self.cameras,
            camera_widths=camera_w,
            camera_heights=camera_h,
            has_renderer=False,
            has_offscreen_renderer=True,
            ignore_done=True,
            use_object_obs=True,
            use_camera_obs=use_camera_obs,  # off -> no per-step render (EGL-safe OSC loops)
            camera_depths=False,  # depth rendered on demand
            seed=seed,
            **_split_kwargs(split),
        )
        self.env = robosuite.make(**env_kwargs)
        self._meta = {
            "task_name": self.task_name,
            "split": self.split,
            "seed": self.seed,
            "camera_h": self.camera_h,
            "camera_w": self.camera_w,
        }

    def reset(self):
        # RLDX_RESET_SEED=<episode_seed> -> reproduce the EXACT scene the fullshot eval
        # generated for that episode, seeded the SAME way as the eval's VideoRecordingWrapper
        # (random.seed + np.random.seed + robosuite env.rng/seed) BEFORE reset. Lets the
        # hybrid run on the IDENTICAL reset layouts fullshot was scored on (true paired
        # comparison). The eval formula: episode_seed = (run_seed + env_idx)*100000 + episode_id.
        rs_env = os.environ.get("RLDX_RESET_SEED")
        if rs_env:
            import random

            sd = int(rs_env)
            random.seed(sd)
            np.random.seed(sd)
            if hasattr(self.env, "seed"):
                self.env.seed = sd
            if hasattr(self.env, "rng"):
                self.env.rng = np.random.default_rng(sd)
        if self.env.hard_reset and not self.env.deterministic_reset:
            # robosuite may collect the old renderer after the new one is active.
            # Release its framebuffer under its own context before replacing the sim.
            context = getattr(self.env.sim, "_render_context_offscreen", None)
            if context is not None:
                context.gl_ctx.make_current()
                context.con.free()
                context.gl_ctx.free()
        return self.env.reset()

    def step(self, flat_action):
        """flat_action: np.ndarray[12] = [eef_pos(3), eef_rot(3), gripper(1),
        base_motion(4), control_mode(1)] in the PandaOmron composite layout."""
        a = np.asarray(flat_action, dtype=np.float64).reshape(-1)
        assert a.shape[0] == self.env.action_dim, (
            f"action dim {a.shape[0]} != env.action_dim {self.env.action_dim}"
        )
        obs, reward, done, info = self.env.step(a)
        return obs, reward, done, info

    def check_success(self):
        return bool(self.env._check_success())

    def get_task_language(self) -> str | None:
        return self.env.get_ep_meta().get("lang")

    def reassemble_env_action(self, unmap_result):
        """Reassemble the unmap result into a flat action using the env's robots."""
        from robosuite.controllers.composite.composite_controller import (
            HybridMobileBase,
        )

        env_action = []
        for robot in self.env.robots:
            cc = robot.composite_controller
            pf = robot.robot_model.naming_prefix
            a = np.zeros(cc.action_limits[0].shape)
            for part_name in cc.part_controllers:
                s, e = cc._action_split_indexes[part_name]
                a[s:e] = unmap_result.pop(f"{pf}{part_name}")
            if isinstance(cc, HybridMobileBase):
                a[-1] = unmap_result.pop(f"{pf}base_mode")
            env_action.append(a)
        return np.concatenate(env_action)

    def get_success_criteria_text(self):
        """Return the success_criteria.md text for this task."""
        env = self.env
        out = []
        try:
            src = inspect.getsource(type(env)._check_success)
            out.append(
                "# SUCCESS CONDITION for this task (env._check_success)\n"
                "# You must make this return True. Object positions are NOT given —\n"
                "# localize every named object/fixture from the camera+world maps.\n\n" + src
            )
            try:
                import robocasa.utils.object_utils as OU

                for fn in sorted(set(re.findall(r"OU\.(\w+)\(", src))):
                    f = getattr(OU, fn, None)
                    if f is not None:
                        try:
                            out.append(f"## helper OU.{fn}\n{inspect.getsource(f)}")
                        except Exception:
                            pass
            except Exception:
                pass
            for fix, meth in sorted(set(re.findall(r"self\.(\w+)\.(\w+)\(", src))):
                obj = getattr(env, fix, None)
                if obj is not None and hasattr(type(obj), meth):
                    try:
                        out.append(
                            f"## {fix}.{meth}\n{inspect.getsource(getattr(type(obj), meth))}"
                        )
                    except Exception:
                        pass
        except Exception as ex:
            out.append(f"(_check_success extraction failed: {ex})")
        return "\n\n".join(out)[:9000]

    def get_task_progress(self):
        """Return the progress dict for this task."""
        env = self.env
        prog = {}
        code = type(env)._check_success.__code__
        try:
            src = inspect.getsource(type(env)._check_success)
            # capture both `self.attr` AND dotted `self.fixture._attr` paths used in the
            # success check (e.g. self.coffee_machine._turned_on) — a bare-attr regex
            # would only grab "coffee_machine" (the fixture object) and miss the real
            # gating flag. Resolve each dotted path to its live scalar/bool value.
            for path in sorted(set(re.findall(r"self\.([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)", src))):
                obj = env
                ok = True
                for part in path.split("."):
                    obj = getattr(obj, part, None)
                    if obj is None:
                        ok = False
                        break
                if not ok:
                    continue
                key = path.replace(".", "_")
                if isinstance(obj, (bool, np.bool_)):
                    prog[key] = bool(obj)
                elif isinstance(obj, (int, np.integer)):
                    prog[key] = int(obj)
                elif isinstance(obj, (float, np.floating)):
                    prog[key] = round(float(obj), 4)
        except Exception:
            pass
        # trace ONE read-only call of _check_success; grab its return-frame locals
        captured = {}

        def _tracer(frame, event, arg):
            if event == "call" and frame.f_code is code:

                def _local(f, e, a):
                    if e == "return":
                        captured.update(f.f_locals)
                    return _local

                return _local
            return None

        old = sys.gettrace()
        try:
            sys.settrace(_tracer)
            env._check_success()
        except Exception:
            pass
        finally:
            sys.settrace(old)
        for k, v in captured.items():
            if k == "self" or k in prog:
                continue
            if isinstance(v, (bool, np.bool_)):
                prog[k] = bool(v)
            elif isinstance(v, (int, np.integer)):
                prog[k] = int(v)
            elif isinstance(v, (float, np.floating)):
                prog[k] = round(float(v), 4)
        return prog

    def get_camera_transform(self, camera_name, height=None, width=None):
        import robosuite.utils.camera_utils as CU

        T = CU.get_camera_transform_matrix(self.env.sim, camera_name, height, width)
        return np.linalg.inv(T)  # T_p2w

    def render_camera(self, camera_name, height, width, depth):
        """sim.render in ROBOSUITE-NATIVE orientation (matches the camera
        transform matrices). rgb uint8 HxWx3, depth metric HxW."""
        import mujoco
        import robosuite.utils.camera_utils as CU

        out = self.env.sim.render(width=width, height=height, camera_name=camera_name, depth=depth)
        error = mujoco.mjr_getError()
        while error:
            if error in (0x0505, 0x0506):  # GL_OUT_OF_MEMORY, GL_INVALID_FRAMEBUFFER_OPERATION
                raise RuntimeError(f"Camera {camera_name} failed GPU readback (GL {error:#06x})")
            error = mujoco.mjr_getError()
        if depth:
            rgb, d = out
            # Sanitize the raw OpenGL normalized depth into [0,1]: replace NaN/inf
            # (degenerate camera pose) then clip numerical overshoot. Otherwise an
            # assertion inside get_real_depth_map crashes the whole env server process.
            d = np.nan_to_num(d, nan=1.0, posinf=1.0, neginf=0.0)
            d = np.clip(d, 0.0, 1.0)
            if d.ndim == 3:
                depth = CU.get_real_depth_map(self.env.sim, d)[..., 0]
            else:
                depth = CU.get_real_depth_map(self.env.sim, d[..., None])[..., 0]
            return rgb, depth
        return out

    def grasp_contact(self):
        """Check if the gripper is currently contacting a task object."""
        try:
            robo = self.env  # robosuite Kitchen env
            grip = robo.robots[0].gripper  # {"right": GripperModel}
            for name, obj in robo.objects.items():
                try:
                    if robo._check_grasp(grip, obj):
                        return True, name
                except Exception:
                    continue
        except Exception:
            pass
        return False, None

    def close(self):
        try:
            self.env.close()
        except Exception:
            pass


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
        """Return the a[6] gripper command for a motion step.
        gripper="hold"/None (DEFAULT for moves) -> SERVO the fingers back to `target_q`,
        the width they had when the motion began. This is the carry-safe hold: the
        gripper action is a CLOSE-VELOCITY command, so a sustained +1 keeps driving the
        fingers shut and SQUEEZES a small object OUT (verified: bread qpos 0.0376 -> 0.0005
        during a +1 carry). Servoing to the grasped width holds the object without crushing
        it and without letting it drift open. A numeric gripper (+1 close / -1 open) is an
        EXPLICIT override and passes through unchanged."""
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
        t = np.asarray(xyz, dtype=np.float64)
        self.set_gripper(-1.0, steps=4)
        r = self.move_to(t + [0, 0, approach_z], gripper=-1.0, step_clip=step_clip)
        if not r.data["ok"]:
            return ToolResult(data={**r.data, "stage": "approach"})
        r = self.move_to(t + [0, 0, grasp_z_offset], gripper=-1.0, step_clip=0.012, tol=0.01)
        if not r.data["ok"]:
            return ToolResult(data={**r.data, "stage": "descent"})
        self.set_gripper(+1.0, steps=14)
        r = self.move_to(t + [0, 0, approach_z + 0.05], gripper="hold", step_clip=0.015)
        if not r.data["ok"]:
            return ToolResult(data={**r.data, "stage": "lift"})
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


_CAMERA_WORLD_ARTIFACTS = {
    "agentview": ("agentview_world.npz", "agentview_world_high.npz"),
    "navview": ("navview_world.npz", None),
    "wrist": ("wrist_world.npz", None),
}


def back_project_batch(
    pixels: Annotated[
        list[Annotated[list[int], Field(min_length=2, max_length=2)]],
        Field(min_length=1, max_length=50),
    ],
    step: int | None = None,
    camera: Literal["agentview", "navview", "wrist"] = "agentview",
    resolution: Literal["high", "low"] = "low",
    *,
    state: EnvState,
) -> ToolResult:
    """Back-project MULTIPLE pixels to world XYZ points in a single call. Loads the world map once and queries all pixels — replaces N separate back_project calls. Returns each pixel's world_xyz plus a summary with median_xyz across valid pixels.

    USE THIS for robust object localization: sample 3-8 pixels on the target object and read summary.median_xyz. Maximum 50 pixels per call.

    Args:
        pixels: List of [row, col] pixel coordinates (max 50)
        step: Depth / world-map step to use (default latest).
        camera: Camera to back-project from (default agentview).
        resolution: Coordinate system for pixels (default low). Use 'low' for the standard 256x256 world map.
    """
    camera = camera or "agentview"
    resolution = resolution or "low"
    if camera not in _CAMERA_WORLD_ARTIFACTS:
        return ToolResult(
            data={"error": f"bad camera '{camera}' (use agentview, navview, or wrist)"}
        )
    low_name, hi_name = _CAMERA_WORLD_ARTIFACTS[camera]
    source_artifact = hi_name if resolution == "high" else low_name
    if source_artifact is None:
        return ToolResult(data={"error": f"{camera} has no {resolution}-resolution world map"})

    try:
        record = state.get(step if step is not None else -1)
    except Exception as exc:
        return ToolResult(data={"error": f"state step not available: {exc}"})
    nn = record.step_idx
    if source_artifact not in record.artifacts:
        return ToolResult(
            data={
                "error": (f"{camera} {resolution}-resolution world map not recorded for step {nn}")
            }
        )

    try:
        world_map = state.load(source_artifact, step=nn)
    except Exception as exc:
        return ToolResult(data={"error": f"{source_artifact} not found for step {nn}: {exc}"})

    results = []
    valid_xyzs = []
    for pixel in pixels:
        if not isinstance(pixel, (list, tuple)) or len(pixel) != 2:
            results.append(
                {
                    "pixel": pixel,
                    "world_xyz": None,
                    "valid": False,
                    "error": "pixel must be [row, col]",
                }
            )
            continue
        row, col = int(pixel[0]), int(pixel[1])
        h, w = world_map.shape[:2]
        if row < 0 or row >= h or col < 0 or col >= w:
            results.append(
                {
                    "pixel": pixel,
                    "world_xyz": None,
                    "valid": False,
                    "error": f"pixel ({row},{col}) out of bounds ({h}x{w})",
                }
            )
            continue
        xyz = world_map[row, col, :3]
        if not np.isfinite(xyz).all() or abs(float(xyz.sum())) <= 1e-6:
            results.append(
                {
                    "pixel": pixel,
                    "world_xyz": None,
                    "valid": False,
                    "error": "invalid world xyz at pixel",
                }
            )
            continue
        results.append(
            {
                "pixel": [row, col],
                "world_xyz": [
                    round(float(xyz[0]), 4),
                    round(float(xyz[1]), 4),
                    round(float(xyz[2]), 4),
                ],
                "valid": True,
                "error": None,
            }
        )
        valid_xyzs.append([float(xyz[0]), float(xyz[1]), float(xyz[2])])

    summary: dict = {
        "valid_count": len(valid_xyzs),
        "total_count": len(pixels),
    }
    if valid_xyzs:
        median = np.median(valid_xyzs, axis=0)
        summary["median_xyz"] = [
            round(float(median[0]), 4),
            round(float(median[1]), 4),
            round(float(median[2]), 4),
        ]

    return ToolResult(
        data={
            "results": results,
            "summary": summary,
            "step": nn,
            "camera": camera,
            "resolution": resolution,
        }
    )


def query_world_map(
    z_min: float = 0.85,
    z_max: float = 0.95,
    x_range: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None,
    y_range: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None,
    camera: Literal["agentview", "navview", "wrist"] = "agentview",
    resolution: Literal["high", "low"] = "low",
    min_cluster_size: int = 10,
    *,
    state: EnvState,
) -> ToolResult:
    """Query the world map by Z-range / XY region to find objects at specific heights. Loads the world map once, filters pixels by z_min <= z <= z_max, optionally restricts to x_range / y_range, then clusters contiguous pixels into objects.

    TYPICAL USES:
    - z_min=0.85, z_max=0.95 -> countertop-height objects
    - z_min=0.0, z_max=0.12, camera='navview' -> walkable floor
    - z_min=0.85, z_max=0.95, x_range=[0,2], y_range=[-3,-1] -> counter objects in a specific quadrant

    Args:
        z_min: Minimum Z in meters (default 0.85 for counter height).
        z_max: Maximum Z in meters (default 0.95 for counter height).
        x_range: Optional X range [min, max] in meters; null = no filter.
        y_range: Optional Y range [min, max] in meters; null = no filter.
        camera: Camera world map to query (default agentview).
        resolution: World map resolution (default low).
        min_cluster_size: Minimum pixels per cluster to report (default 10).
    """
    if camera not in _CAMERA_WORLD_ARTIFACTS:
        return ToolResult(
            data={"error": f"bad camera '{camera}' (use agentview, navview, or wrist)"}
        )
    low_name, hi_name = _CAMERA_WORLD_ARTIFACTS[camera]
    source_artifact = hi_name if resolution == "high" else low_name
    if source_artifact is None:
        return ToolResult(data={"error": f"{camera} has no {resolution}-resolution world map"})

    try:
        record = state.get(-1)
    except Exception:
        return ToolResult(data={"error": "no state trace available"})
    nn = record.step_idx
    if source_artifact not in record.artifacts:
        return ToolResult(
            data={"error": (f"{camera} {resolution}-resolution world map not found for step {nn}")}
        )
    try:
        world_map = state.load(source_artifact, step=nn)
    except Exception:
        return ToolResult(
            data={"error": (f"{camera} {resolution}-resolution world map not found for step {nn}")}
        )

    z = world_map[:, :, 2]
    mask = (z >= z_min) & (z <= z_max) & np.isfinite(z)
    if x_range:
        x = world_map[:, :, 0]
        mask &= (x >= x_range[0]) & (x <= x_range[1])
    if y_range:
        y = world_map[:, :, 1]
        mask &= (y >= y_range[0]) & (y <= y_range[1])

    ys, xs = np.where(mask)
    total_pixels = len(ys)
    if total_pixels < min_cluster_size:
        return ToolResult(
            data={
                "clusters": [],
                "summary": {"total_clusters": 0, "total_pixels_matched": 0},
            }
        )

    h, w = world_map.shape[:2]
    grid_cells = max(8, min(32, h // 32))
    cell_h = max(1, h // grid_cells)
    cell_w = max(1, w // grid_cells)
    cells: dict[tuple[int, int], dict] = {}
    for i in range(0, len(ys), 5):
        y, x = int(ys[i]), int(xs[i])
        gy, gx = y // cell_h, x // cell_w
        key = (gy, gx)
        if key not in cells:
            cells[key] = {"pixels": [], "world_pts": []}
        cells[key]["pixels"].append((y, x))
        cells[key]["world_pts"].append(world_map[y, x, :3])

    clusters = []
    for data in cells.values():
        if len(data["pixels"]) < min_cluster_size:
            continue
        pts = np.array(data["world_pts"])
        center = np.median(pts, axis=0)
        bbox_min = pts.min(axis=0)
        bbox_max = pts.max(axis=0)
        center_idx = len(data["pixels"]) // 2
        clusters.append(
            {
                "center_xyz": [
                    round(float(center[0]), 4),
                    round(float(center[1]), 4),
                    round(float(center[2]), 4),
                ],
                "pixel_count": len(data["pixels"]),
                "bbox_xyz": {
                    "min": [
                        round(float(bbox_min[0]), 4),
                        round(float(bbox_min[1]), 4),
                        round(float(bbox_min[2]), 4),
                    ],
                    "max": [
                        round(float(bbox_max[0]), 4),
                        round(float(bbox_max[1]), 4),
                        round(float(bbox_max[2]), 4),
                    ],
                },
                "sample_pixels": [list(data["pixels"][center_idx])],
            }
        )

    clusters.sort(key=lambda c: -c["pixel_count"])
    return ToolResult(
        data={
            "clusters": clusters[:20],
            "summary": {
                "total_clusters": len(clusters[:20]),
                "total_pixels_matched": total_pixels,
            },
        }
    )
