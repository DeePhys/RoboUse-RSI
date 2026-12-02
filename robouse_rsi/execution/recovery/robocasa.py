from __future__ import annotations

import math
import os
from collections.abc import Mapping
from typing import Any

import numpy as np

from robouse_rsi.config.control.robocasa import (
    _FAULT_STOPS,
    AIM_MAX_BOTTOM_M,
    AIM_MAX_STEPS,
    AIM_MAX_TILT_DEG,
    AIM_MIN_PIX_FIXED,
    AIM_RELOOK_R_M,
    CONTACT_FORCE_ABORT_N,
    DEFAULT_CAMERA_KEYS,
    MAIN_CAMERA,
    MAX_STEP_M,
    MAX_STEP_RAD,
    PIXEL_FRAME,
)
from robouse_rsi.integrations.benchmarks.control.robocasa_service import RoboCasaMotionMixin
from robouse_rsi.integrations.benchmarks.control.robocasa_support import (
    AimStepCap,
    _DirectEnvHandle,
    _grip_empty_w_for,
)
from robouse_rsi.orchestration.recovery.planning.robocasa_rules import (
    RoboCasaPlanRules,
    _repair_gate_check,
)


class RoboCasaExecutionMixin(RoboCasaPlanRules, RoboCasaMotionMixin):
    def _push_undo(self, name: str) -> None:
        """Record rigid-body poses in the scene before an action; compared afterwards to write what was hit into the return value."""
        try:
            self._last_action_poses = self._free_body_poses()
        except Exception:
            self._last_action_poses = None

    def _finish_action(self, result: dict[str, Any]) -> dict[str, Any]:
        """Compare free rigid bodies after an action and write what was hit into the return value."""
        if self._round_budget is None or self._last_action_poses is None:
            return result
        # The model only gets proprioception back: wrist contact force. Real robots have this sensor.
        out = {
            **result,
            "wrist_contact_force": self._wrist_contact_force(),
            "actions_used": int(self._round_used),
            "actions_budget": int(self._round_budget),
        }
        # Actual object displacement is recorded only on the harness side for post-hoc collision rates; never returned.
        try:
            before = self._last_action_poses or {}
            after = self._free_body_poses()
            held = self._grasped_body_ids()
            worst_move = worst_tilt = 0.0
            for b, (p1, q1) in after.items():
                if b in held:
                    continue
                p0, q0 = before.get(b, (p1, q1))
                worst_move = max(
                    worst_move, float(np.linalg.norm(np.asarray(p1) - np.asarray(p0))) * 100.0
                )
                worst_tilt = max(worst_tilt, self._tilt_deg(np.asarray(q0), np.asarray(q1)))
            self._collateral_log.append(
                {
                    "t": int(self._step_count),
                    "moved_cm": round(worst_move, 1),
                    "tilt_deg": round(worst_tilt),
                }
            )
        except Exception:
            pass
        return out

    def _capture_takeover_pose(self) -> dict[str, Any] | None:
        """Record the end-effector position, orientation and gripper aperture at takeover, for retreat."""
        try:
            from robouse_rsi.integrations.benchmarks.observations.robocasa import _gripper_aperture

            return {
                "eef_pos": [float(v) for v in np.asarray(self._obs_value("robot0_eef_pos"))],
                "eef_quat": [float(v) for v in np.asarray(self._obs_value("robot0_eef_quat"))],
                "aperture_m": float(_gripper_aperture(self._policy_obs)),
                "step_count": int(self._step_count),
            }
        except Exception:
            return None

    def aim(self, step: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Grasp the object the robot's depth cameras see near the last missed grasp (or near the hand).

        ``hint`` = [row, col] in a camera's native 512 frame of the WRIST camera names the object; without it the
        thing nearest the last empty closure (else the fingertips) is taken. ``z`` = "mid" | "top" | metres above the
        support. Results: held (closed and the object came up); closed_empty / slipped (fingers opened again);
        no_object; too_wide; blocked (the descent stopped more than 1.5 cm above the grasp height).
        """
        self._require_env()
        try:
            from robouse_rsi.robotics.perception import grasp as ga
        except ImportError:  # pragma: no cover
            import grasp_aim as ga  # type: ignore[no-redef]
        # in cabinets / microwaves the nearest blob is often a wall or shelf edge.
        # Prefer a finger-sized thing within 25 cm of the last grasp, search at most 30 cm, footprint > 22 cm = furniture.
        ga.NEAR_REF_M = float(os.environ.get("AIM_NEAR_REF_M", "0.25"))
        ga.BLOB_R_WIDE_M = float(os.environ.get("AIM_R_WIDE_M", "0.30"))
        ga.BLOB_MAX_XY_M = float(os.environ.get("AIM_MAX_XY_M", "0.22"))
        # depth blobs read 0.5-1 cm wide; RoboCasa objects measured 7.5-7.9 cm were refused as
        # too_wide by the 0.4 cm-per-side margin. Accept up to the full 8 cm opening.
        ga.WIDTH_MARGIN_M = float(os.environ.get("AIM_WIDTH_MARGIN_M", "0.0"))
        step = dict(step or {})
        hint = step.get("hint")
        hint_xyz = None
        if hint is not None:
            # the hint is a point in the wrist image the model is looking at NOW (0-1000 frame, see
            # PIXEL_FRAME). aim moves the camera before it looks, so turn the hint into a 3-D point first and
            # aim at the thing nearest that point.
            size = int(self._render_size)
            hr = int(min(size - 1, max(0, round(float(list(hint)[0]) * size / PIXEL_FRAME))))
            hc = int(min(size - 1, max(0, round(float(list(hint)[1]) * size / PIXEL_FRAME))))
            hint_xyz = np.asarray(
                self.unproject(hr, hc, camera="wrist")["world_xyz"], dtype=np.float64
            )
            hint = None
        z_mode = step.get("z") or "mid"
        if isinstance(z_mode, str):
            z_mode = z_mode.strip().lower()
        hover = float(step.get("hover", ga.HOVER_M))
        self._spend_action("aim")
        saved_budget, saved_used = self._round_budget, self._round_used
        self._round_budget = None  # the sub-moves below are part of this one action
        n0 = int(self._step_count)
        self._aim_cap_at = n0 + AIM_MAX_STEPS
        out: dict[str, Any] = {
            "hint": hint,
            "z": z_mode,
            "blobs": 0,
            "plane_z": None,
            "chosen": None,
            "how": None,
            "yaw_deg": None,
            "target_xyz": None,
        }
        from robouse_rsi.integrations.benchmarks.observations.robocasa import _gripper_aperture

        def width():
            return float(_gripper_aperture(self._policy_obs))

        def eef():
            return np.asarray(self._obs_value("robot0_eef_pos"), dtype=np.float64)

        def finish(result: str) -> dict[str, Any]:
            e, t = eef(), out.get("target_xyz")
            out.update(
                {
                    "result": result,
                    "ok": result in self._AIM_OK,
                    "final_dist_m": (
                        round(float(np.linalg.norm(e - np.asarray(t))), 4) if t else None
                    ),
                    "sim_steps": int(self._step_count) - n0,
                    "step_count": int(self._step_count),
                }
            )
            return out

        try:
            if width() < 0.03:
                self.gripper("open")
            miss = self._grasp_events[-1] if self._grasp_events else None
            e0 = eef()
            ref = np.asarray(miss["eef"], dtype=np.float64) if miss else e0
            if hint_xyz is not None:
                ref = hint_xyz
                out["hint_xyz"] = [round(float(v), 3) for v in hint_xyz]
            look = np.array([ref[0], ref[1], max(float(ref[2]) + ga.LOOK_FROM_M, float(e0[2]))])
            if float(np.linalg.norm(look - e0)) > 0.01:
                self.move_to(look.tolist(), gripper="open")
            # with the gripper pointing sideways (a cabinet / shelf approach) the wrist camera saw
            # the shelf, not the surface below ("no_object"). Turn the approach axis (eef local z) straight down first.
            try:
                from scipy.spatial.transform import Rotation as _R

                q = np.asarray(self._obs_value("robot0_eef_quat"), dtype=np.float64)
                cur = _R.from_quat(q)
                a = cur.as_matrix()[:, 2]
                tilt = float(np.degrees(np.arccos(np.clip(np.dot(a, [0.0, 0.0, -1.0]), -1.0, 1.0))))
                out["tilt_deg"] = round(tilt, 1)
                if tilt > AIM_MAX_TILT_DEG:
                    align, _ = _R.align_vectors([[0.0, 0.0, -1.0]], [a])
                    before, after = self._retreat_rotation((align * cur).as_quat(), -1.0)
                    out["tilt_after_deg"] = after
            except Exception as exc:  # never let the re-orientation itself kill the aim
                if isinstance(exc, AimStepCap):
                    raise
                out["tilt_error"] = f"{type(exc).__name__}: {exc}"[:100]
            size = int(self._render_size)
            scene = self._aim_scene(ga, ref, out, size)
            if scene["plane"] is None:
                # no support plane in any view -- look again from 10 cm higher (wider wrist view) once
                self.move_to((eef() + np.array([0.0, 0.0, 0.10])).tolist(), gripper="open")
                out["looked_twice"] = True
                scene = self._aim_scene(ga, ref, out, size)

            # a graspable thing stands on the support plane, and a third-person
            # view's 12-18 pixel fragment (often floating 16-23 cm up: a shelf lip, a door edge) is noise.
            # Those closed on nothing or slipped 9 of 10 times; wrist-view blobs with real area held 4 of 4.
            def keep(bs):
                return [
                    b
                    for b in bs
                    if b.bottom <= AIM_MAX_BOTTOM_M
                    and (getattr(b, "view", "wrist") == "wrist" or b.pixels >= AIM_MIN_PIX_FIXED)
                ]

            plane, raw = scene["plane"], scene["blobs"]
            blobs = keep(raw)
            out["blobs_dropped"] = len(raw) - len(blobs)
            if plane is not None and not blobs:
                # the wrist sees nothing at the last grasp point but a fixed camera sees a
                # small candidate elsewhere -- move the wrist camera over the nearest candidate and look again;
                # it is grasped only if that second look confirms it.
                cands = [
                    b
                    for b in raw
                    if b.bottom <= AIM_MAX_BOTTOM_M
                    and float(np.hypot(*(b.centre[:2] - ref[:2]))) <= AIM_RELOOK_R_M
                ]
                if cands:
                    c = min(cands, key=lambda b: float(np.hypot(*(b.centre[:2] - ref[:2]))))
                    ref = np.array([c.centre[0], c.centre[1], float(plane.z) + 0.02])
                    look2 = np.array(
                        [ref[0], ref[1], float(plane.z) + max(c.top, 0.05) + ga.LOOK_FROM_M]
                    )
                    self.move_to(look2.tolist(), gripper="open")
                    out["relooked"] = [round(float(v), 3) for v in c.centre]
                    scene = self._aim_scene(ga, ref, out, size)
                    plane, raw = scene["plane"] or plane, scene["blobs"]
                    blobs = keep(raw)
            out["blobs"] = len(blobs)
            if plane is None or not blobs:
                return finish("no_object")
            out["plane_z"] = round(float(plane.z), 4)
            blob, how = ga.choose_blob(blobs, hint_pixel=hint, ref_xyz=ref)
            pose = ga.aim_pose(
                blob, plane, _DirectEnvHandle(self).eef_quat, z_mode=z_mode, hover=hover
            )
            out.update(
                {
                    "chosen": blob.summary(),
                    "how": how,
                    "yaw_deg": round(math.degrees(pose["yaw"]), 1),
                    "target_xyz": [round(float(v), 4) for v in pose["grasp"]],
                }
            )
            if not pose["fits"]:
                return finish("too_wide")
            self.move_to([float(v) for v in pose["hover"]], gripper="open")
            yaw = float(pose["yaw"])
            while abs(yaw) > 0.03:
                d = max(-MAX_STEP_RAD, min(MAX_STEP_RAD, yaw))
                self.rotate([0.0, 0.0, d], gripper="open")
                yaw -= d
            self.move_to([float(v) for v in pose["grasp"]], gripper="open")
            if float(eef()[2]) > float(pose["grasp"][2]) + 0.015:
                return finish("blocked")
            self.gripper("close")
            empty = _grip_empty_w_for(self._current_task())
            out["width_after_close_mm"] = round(1000.0 * width(), 1)
            if width() < empty:
                self.gripper("open")
                return finish("closed_empty")
            self.lift(
                0.03, gripper="close"
            )  # keep squeezing on the way up ("hold" would let the squeeze go)
            out["width_after_lift_mm"] = round(1000.0 * width(), 1)
            if width() < empty:
                self.gripper("open")
                return finish("slipped")
            return finish("held")
        except AimStepCap:
            try:
                self._aim_cap_at = None
                self.gripper("open")
            except Exception:
                pass
            return finish("step_cap")
        finally:
            self._aim_cap_at = None
            self._round_budget, self._round_used = saved_budget, saved_used

    def _aim_scene(self, grasp, reference, result, size):
        views = []
        render_errors = {}
        for camera in ("wrist",) + tuple(key for key in DEFAULT_CAMERA_KEYS if key != "wrist"):
            try:
                views.append(
                    (
                        camera,
                        self._render_depth(camera, size),
                        self._pixel_to_world_matrix(camera, size),
                    )
                )
            except Exception as exc:
                render_errors[camera] = f"{type(exc).__name__}: {exc}"[:120]
        scene = grasp.analyse_views(
            views,
            ref_xyz=reference,
            hand_xyz=np.asarray(self._obs_value("robot0_eef_pos"), dtype=np.float64),
        )
        result["views"] = {
            **dict(scene.get("views", {}).items()),
            **{camera: "render failed " + error for camera, error in render_errors.items()},
        }
        position = np.asarray(self._obs_value("robot0_eef_pos"), dtype=np.float64)
        result["look_xyz"] = [round(float(value), 3) for value in position]
        return scene

    def _resolve_plan_target(self, target: Any) -> tuple[list[float], dict[str, Any]]:
        """Resolve targets in a plan to world coordinates.

        Two forms are allowed: ``{"xyz": [x, y, z]}``, or ``{"pixel": [row, col],
        "camera": "primary", "dz": 0.05}``. The latter is unprojected server-side plus a z offset --
        the model localizes by clicking pixels on rendered images and cannot be expected to compute 3-D coordinates up front.
        """
        if not isinstance(target, dict):
            raise ValueError("target must be an object with 'xyz' or 'pixel'")
        if "xyz" in target:
            xyz = [float(v) for v in target["xyz"]]
            if len(xyz) != 3:
                raise ValueError("target.xyz must have 3 numbers")
            return xyz, {"from": "xyz"}
        if "pixel" not in target:
            raise ValueError("target needs either 'xyz' or 'pixel'")
        row_in, col_in = (float(v) for v in target["pixel"])
        size = int(self._render_size)
        row = int(min(size - 1, max(0, round(row_in * size / PIXEL_FRAME))))
        col = int(min(size - 1, max(0, round(col_in * size / PIXEL_FRAME))))
        camera = str(target.get("camera") or MAIN_CAMERA).strip().lower()
        camera = next(
            (k for k in DEFAULT_CAMERA_KEYS if k in camera), camera
        )  # "secondary camera" -> "secondary"
        hit = self.unproject(row=row, col=col, camera=camera)
        # unproject returns the key world_xyz (not xyz). Reading the wrong key raises at the move_to step
        # a KeyError, aborting the whole plan -- and pixel targeting is exactly the form the model uses most.
        xyz = [float(v) for v in hit["world_xyz"]]
        dz = float(target.get("dz") or 0.0)
        xyz[2] += dz
        return xyz, {
            "from": "pixel",
            "pixel": [row, col],
            "point": [row_in, col_in],
            "frame": PIXEL_FRAME,
            "camera": camera,
            "dz": dz,
        }

    def execute_plan(self, plan: Any, max_steps: int = 8) -> dict[str, Any]:
        """Execute a plan in order, stopping and returning at a checkpoint or abort condition.

        Returns a per-step log (each step's op, resolved target, end-effector pose, gripper aperture, wrist contact force,
        whether the servo reached the target), the step it stopped at, why it stopped, the remaining unexecuted steps, and the
        state plus three-camera renders at the moment it stopped. From these the model decides whether to continue, replan, or finish.

        Abort conditions (stop on any; remaining steps are returned unchanged):
          * ``budget``      -- action budget exhausted, or the episode's step budget is used up (the judge's
                               own steps count too, see _raw_step; it stops before the step that would cross it)
          * ``closed_empty``-- gripper aperture below GRIP_EMPTY_W after closing, i.e. it grasped air;
                               later steps written assuming "already holding" are all meaningless
          * ``servo_missed``-- the move_to / lift servo did not get within tolerance (primitives' ok=False)
          * ``move_clipped``-- the target exceeded the per-action allowance and was clipped; where it ended up is not where the model wanted
          * ``contact``     -- wrist contact force above threshold
          * ``error``       -- invalid parameters or the primitive raised
        """
        # Lazy import, as in _proprio_state: this module pulls in robosuite, and a top-level import would slow startup.
        from robouse_rsi.integrations.benchmarks.observations.robocasa import _gripper_aperture

        self._require_env()
        if not isinstance(plan, (list, tuple)) or not plan:
            raise ValueError("plan must be a non-empty list of steps")
        if len(plan) > int(max_steps):
            raise ValueError(f"plan has {len(plan)} steps; at most {int(max_steps)} are allowed")

        log: list[dict[str, Any]] = []
        stop_reason = "plan_complete"
        stopped_at: int | None = None

        for i, raw in enumerate(plan):
            # Run the whole plan through the bare-policy gate before executing any step: on violation it is returned unchanged,
            # with nothing executed. Abandoning halfway is harder to recover from than rejecting outright -- the model would get a half-changed
            # world and first have to work out which steps took effect.
            if i == 0:
                bad = self._plan_gate_error(plan)
                if bad is not None:
                    stop_reason, stopped_at = "error", -1
                    log.append(
                        {
                            "step": bad[0],
                            "op": str(plan[bad[0]].get("op"))
                            if isinstance(plan[bad[0]], dict)
                            else "policy",
                            "error": bad[1],
                        }
                    )
                    break
            if not isinstance(raw, dict) or "op" not in raw:
                stop_reason, stopped_at = "error", i
                log.append({"step": i, "error": "each step needs an 'op'"})
                break
            op = str(raw["op"])
            if op not in self._PLAN_OPS:
                stop_reason, stopped_at = "error", i
                log.append(
                    {"step": i, "op": op, "error": f"unknown op; allowed: {sorted(self._PLAN_OPS)}"}
                )
                break
            left = self._episode_steps_left() if self._charge_clock else None
            if left is not None and left <= 0:
                stop_reason, stopped_at = "budget", i
                log.append(
                    {
                        "step": i,
                        "op": op,
                        "error": "not run: the episode's step budget is used up, your own moves included",
                    }
                )
                break
            eef_before = [float(v) for v in np.asarray(self._obs_value("robot0_eef_pos"))]
            entry: dict[str, Any] = {
                "step": i,
                "op": op,
                "eef_before": [round(v, 4) for v in eef_before],
            }
            steps_before = int(self._step_count)
            try:
                grip = raw.get("gripper", "hold")
                if op == "move_to":
                    xyz, how = self._resolve_plan_target(raw.get("target"))
                    entry["target"] = [round(v, 4) for v in xyz]
                    entry["target_from"] = how
                    res = self.move_to(xyz=xyz, gripper=grip)
                elif op == "nudge":
                    res = self.nudge(dxyz=raw["dxyz"], gripper=grip)
                    entry["dxyz"] = [round(float(v), 4) for v in raw["dxyz"]]
                elif op == "lift":
                    res = self.lift(dz=float(raw["dz"]), gripper=grip)
                    entry["dz"] = round(float(raw["dz"]), 4)
                elif op == "policy":
                    # Hand back to the embodied policy. harness_advance itself does not charge the budget (that is the harness advancing
                    # the experiment), but here it is an action the model chose to spend, so it is charged manually per chunk.
                    # The internal call does not go through _dispatch, so the privilege gate does not misfire -- running the frozen policy
                    # leaks no ground truth, and the treatment arm does the same thing in every window anyway.
                    n = max(1, min(int(raw.get("chunks", 1)), self._PLAN_POLICY_MAX_CHUNKS))
                    used_pc = int(getattr(self, "_round_policy_chunks", 0))
                    if used_pc + n > self._PLAN_POLICY_MAX_TOTAL:
                        n = max(0, self._PLAN_POLICY_MAX_TOTAL - used_pc)
                    if n <= 0:
                        stop_reason, stopped_at = "policy_cap", i
                        entry["error"] = (
                            f"policy hand-back allowance for this intervention "
                            f"({self._PLAN_POLICY_MAX_TOTAL} chunks) is used up; "
                            f"finish the repair with your own steps or answer fixed"
                        )
                        log.append(entry)
                        break
                    if self._round_budget is not None and self._round_used + n > self._round_budget:
                        n = max(0, int(self._round_budget) - int(self._round_used))
                    if n <= 0:
                        stop_reason, stopped_at = "budget", i
                        entry["error"] = "no budget left for a policy step"
                        log.append(entry)
                        break
                    # The charge stays on: _raw_step counts each policy step as it runs and
                    # harness_advance writes back the same total at its end (no double count). A
                    # hand-back that raises part-way (policy server 500, render error) keeps the
                    # steps it ran charged. Its limit min(horizon, budget - committed) keeps it
                    # inside the budget, so _raw_step's refusal never fires in here.
                    # right after a held aim the policy, handed an object, opened the gripper and
                    # dropped it in 5 of 6 cases. A hand-back right after a held aim (or with "hold": true) keeps the
                    # gripper shut while the policy moves the arm; "hold": false turns that off.
                    hold = raw.get("hold")
                    if hold is None:
                        hold = any(
                            isinstance(e, dict)
                            and e.get("op") == "aim"
                            and (e.get("aim") or {}).get("result") == "held"
                            for e in log
                        )
                    entry["hold"] = bool(hold)
                    self._grip_hold = bool(hold)
                    try:
                        adv = self.harness_advance(num_chunks=n, frame_size=128)
                    finally:
                        self._grip_hold = False
                    self._round_used += n
                    self._round_policy_chunks = used_pc + n
                    entry["policy_chunks_left"] = max(
                        0, self._PLAN_POLICY_MAX_TOTAL - self._round_policy_chunks
                    )
                    res = {"ok": True}
                    entry["chunks"] = n
                    entry["policy_done"] = bool(adv.get("done"))
                    entry["policy_task_success"] = bool(adv.get("task_success"))
                    entry["committed_timestep"] = adv.get("committed_timestep")
                elif op == "rotate":
                    res = self.rotate(drot=raw["drot"], gripper=grip)
                    entry["drot"] = [round(float(v), 4) for v in raw["drot"]]
                elif op == "aim":
                    res = self.aim(raw)
                    entry["aim"] = {k: res.get(k) for k in self._AIM_ENTRY_KEYS}
                elif op == "retreat":
                    res = self.retreat(to=str(raw.get("to") or "takeover"))
                    entry["retreat"] = {
                        k: res.get(k)
                        for k in (
                            "to",
                            "fingers",
                            "rot_before_deg",
                            "rot_after_deg",
                            "final_dist_m",
                        )
                    }
                else:  # gripper
                    state = str(raw.get("state") or raw.get("action") or "close")
                    res = self.gripper(action=state)
                    entry["state"] = state
            except Exception as exc:  # also reached when a budget is spent (_spend_action raises RuntimeError, _raw_step EpisodeStepBudgetExhausted)
                entry["error"] = f"{type(exc).__name__}: {exc}"
                entry["sim_steps"] = int(self._step_count) - steps_before
                log.append(entry)
                stopped_at = i
                stop_reason = "budget" if "budget" in str(exc).lower() else "error"
                break

            width = float(_gripper_aperture(self._policy_obs))
            force = self._wrist_contact_force()
            eef_after = [float(v) for v in np.asarray(self._obs_value("robot0_eef_pos"))]
            entry.update(
                {
                    "eef_after": [round(v, 4) for v in eef_after],
                    "moved_cm": round(
                        float(np.linalg.norm(np.asarray(eef_after) - np.asarray(eef_before)))
                        * 100.0,
                        2,
                    ),
                    "width_mm": round(width * 1000.0, 1),
                    "wrist_contact_force": force,
                    "servo_ok": bool(res.get("ok", True)),
                    "final_dist_m": (
                        round(float(res["final_dist"]), 4)
                        if res.get("final_dist") is not None
                        else None
                    ),
                    "actions_used": int(self._round_used),
                    # simulator steps this step took; in a judge window each of them came off the episode clock
                    "sim_steps": int(self._step_count) - steps_before,
                }
            )
            if res.get("clipped_to_m") is not None:
                entry["clipped_to_m"] = res["clipped_to_m"]
                entry["requested_dist_m"] = res.get("requested_dist_m")
            # How far this step "meant to go". nudge: the clipped norm; lift: dz; move_to: distance to the target
            # (the clipped allowance if clipped). Compare with moved_cm to tell whether the servo ran away.
            req_m = None
            if op == "nudge":
                req_m = res.get("applied_norm_m")
            elif op == "lift":
                req_m = min(abs(float(raw.get("dz") or 0.0)), MAX_STEP_M)
            elif op == "move_to":
                req_m = (
                    res.get("clipped_to_m")
                    if res.get("clipped_to_m") is not None
                    else res.get("requested_dist_m")
                )
            elif op == "retreat":
                req_m = res.get("requested_dist_m")
            if req_m is not None:
                entry["requested_cm"] = round(float(req_m) * 100.0, 1)
                if entry["moved_cm"] > max(
                    self._OVERSHOOT_FACTOR * entry["requested_cm"], self._OVERSHOOT_MIN_CM
                ):
                    entry["overshoot"] = True
            log.append(entry)

            # Abort conditions, hardest to softest
            # The episode's step budget is used up (the judge's own steps count too): nothing more can run.
            left = self._episode_steps_left() if self._charge_clock else None
            if left is not None and left <= 0:
                stop_reason, stopped_at = "budget", i
                break
            if (
                op == "gripper"
                and entry["state"] == "close"
                and width < _grip_empty_w_for(self._current_task())
            ):
                stop_reason, stopped_at = "closed_empty", i
                break
            if op == "aim" and (entry.get("aim") or {}).get("result") not in self._AIM_OK:
                stop_reason, stopped_at = "aim_" + str((entry.get("aim") or {}).get("result")), i
                break
            if entry.get("overshoot"):
                stop_reason, stopped_at = "overshoot", i
                break
            if entry.get("clipped_to_m") is not None:
                stop_reason, stopped_at = "move_clipped", i
                break
            if op in ("move_to", "lift", "retreat") and not entry["servo_ok"]:
                stop_reason, stopped_at = "servo_missed", i
                break
            if force == force and force > CONTACT_FORCE_ABORT_N:  # NaN does not trigger
                stop_reason, stopped_at = "contact", i
                break
            if self._round_budget is not None and self._round_used >= self._round_budget:
                stop_reason, stopped_at = "budget", i
                break
            if op in self._PLAN_CHECKPOINT_OPS or bool(raw.get("checkpoint")):
                stop_reason, stopped_at = "checkpoint", i
                break

        if stop_reason in _FAULT_STOPS:
            self._window_faults = int(getattr(self, "_window_faults", 0)) + 1
        remaining = list(plan[(stopped_at + 1) :]) if stopped_at is not None else []
        out: dict[str, Any] = {
            "executed": log,
            "stop_reason": stop_reason,
            "stopped_at": stopped_at,
            "remaining": remaining,
            "remaining_count": len(remaining),
            "actions_used": int(self._round_used),
            "actions_budget": (int(self._round_budget) if self._round_budget is not None else None),
            "state": self._proprio_state(),
        }
        # Three-camera images at the stopping moment: the model relies on them next to confirm whether the object moved with the hand.
        try:
            frames = self.render()
            # render() returns the key "rgb", not "frames" -- this used to be wrong, and the model got not a single image at checkpoints,
            # only the per-step log. Whether "the object moved with the hand" after a lift can only be seen in images,
            # so missing images defeated the only verification point of plan-once.
            out["frames"] = frames.get("rgb")
            out["cameras"] = frames.get("cameras")
        except Exception as exc:
            out["render_error"] = f"{type(exc).__name__}: {exc}"
        return out

    def _plan_gate_error(self, plan):
        error = self._policy_step_gate(plan)
        if error is not None:
            return error
        try:
            episode = self._episode or {}
            return _repair_gate_check(
                str(episode.get("task", "")),
                plan,
                int(getattr(self, "_round_policy_chunks", 0)),
                int(getattr(self, "_window_faults", 0)),
                eef_pos=[float(value) for value in np.asarray(self._obs_value("robot0_eef_pos"))],
                resolve_xyz=self._resolve_plan_target,
                rules=self.plan_rules,
            )
        except Exception:
            return None
