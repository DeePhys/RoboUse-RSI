"""Native robocasa_service motion; runtime supplies execution budgets and method-policy hooks."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from robouse_rsi.config.control.robocasa import (
    ANCHOR_TOL_M,
    BASE_MAX_CMD,
    BASE_MAX_STEPS,
    GRIP_EMPTY_W,
    GRIPPER_STEPS,
    LIFT_MAX_STEPS,
    LIFT_STEP_CLIP,
    MAX_STEP_M,
    MAX_STEP_RAD,
    MOVE_TO_FREE_MAX_M,
    MOVE_TO_MAX_STEPS,
    MOVE_TO_STEP_CLIP,
    MOVE_TO_TOL,
    RECALL_MAX_M,
    ROTATE_SUBSTEPS,
)
from robouse_rsi.integrations.benchmarks.control.robocasa import RecoveryPrimitives
from robouse_rsi.integrations.benchmarks.control.robocasa_support import (
    _DirectEnvHandle,
    _servo_steps,
)


class RoboCasaMotionMixin:
    def _primitive_driver(self) -> RecoveryPrimitives:
        if self._primitives is None:
            env = self._require_env()
            self._primitives = RecoveryPrimitives(
                _DirectEnvHandle(self), action_dim=int(env.action_dim)
            )
        return self._primitives

    def retreat(self, to: str = "takeover") -> dict[str, Any]:
        """Return the hand to its pose at the takeover of this intervention and restore the gripper to its takeover aperture, without touching the scene.

        This is the "hand back as found" of non-rollback runs: after a failed repair, stop repairing from the runaway spot and instead retreat
        to a point the policy itself reached, then hand back. Difference from reset_window: only the arm moves, not objects,
        and the step clock is not rewound. Position uses a closed-loop servo (the takeover point was visited this episode, so the per-step limit does not apply);
        orientation rotates back step by step from the axis-angle difference; if it cannot (residual stops shrinking) it stops and reports the residual.
        """
        self._require_env()
        if to == "pre_grasp":
            pg = self._pre_grasp_pose
            if not pg:
                raise RuntimeError(
                    "no pre-grasp pose recorded this episode (no empty closure yet); "
                    "use retreat without 'to', or a move_to"
                )
            pose = {"eef_pos": pg["eef"], "eef_quat": pg["quat"], "aperture_m": 0.05}
        else:
            to = "takeover"
            pose = self._takeover_pose
            if not pose:
                raise RuntimeError(
                    "no takeover pose recorded for this intervention; retreat is unavailable"
                )
        self._spend_action("retreat")
        drv = self._primitive_driver()
        was_open = float(pose["aperture_m"]) >= GRIP_EMPTY_W
        grip = -1.0 if was_open else 1.0
        # Release first: undoing means dropping anything picked up during the repair (if the hand was open at takeover).
        if was_open:
            drv.open_gripper(steps=GRIPPER_STEPS)
        cur = np.asarray(self._obs_value("robot0_eef_pos"), dtype=np.float64)
        target = np.asarray(pose["eef_pos"], dtype=np.float64)
        req = float(np.linalg.norm(target - cur))
        mv = drv.move_to(
            target,
            gripper=grip,
            step_clip=MOVE_TO_STEP_CLIP,
            max_steps=_servo_steps(req, MOVE_TO_MAX_STEPS * 3),
            tol=MOVE_TO_TOL,
        )
        self._refresh_observation()
        rot_before, rot_after = self._retreat_rotation(
            np.asarray(pose["eef_quat"], dtype=np.float64), grip
        )
        self._refresh_observation()
        out = {
            "ok": bool(mv.get("ok", False)),
            "final_dist": mv.get("final_dist"),
            "final_dist_m": (
                round(float(mv["final_dist"]), 4) if mv.get("final_dist") is not None else None
            ),
            "requested_dist_m": round(req, 4),
            "rot_before_deg": rot_before,
            "rot_after_deg": rot_after,
            "fingers": "open" if was_open else "close",
            "to": to,
            "eef": np.asarray(self._obs_value("robot0_eef_pos")).tolist(),
            "gripper_qpos": mv.get("gripper_qpos"),
            "step_count": int(self._step_count),
        }
        return self._finish_action(out)

    def _retreat_rotation(
        self, target_quat: np.ndarray, grip: float
    ) -> tuple[float | None, float | None]:
        """Rotate the wrist to target_quat (xyzw) in a few steps, stopping if the residual stops shrinking. Returns (before, after) residual in degrees.

        the rotation action is not a world-frame rotvec (2 of 3 restores never converged; turning the
        base frame alone fixed only some). Like move_to's position jacobian, the rotation jacobian is measured: three small
        probe rotations, world rotvec change per unit action, then each step solves for the action. Proprioception only."""
        try:
            from scipy.spatial.transform import Rotation as R
        except Exception:
            return None, None
        drv = self._primitive_driver()

        def quat() -> np.ndarray:
            return np.asarray(self._obs_value("robot0_eef_quat"), dtype=np.float64)

        def residual() -> np.ndarray:
            return (R.from_quat(target_quat) * R.from_quat(quat()).inv()).as_rotvec()

        try:
            rv = residual()
        except Exception:
            return None, None
        before = float(np.degrees(np.linalg.norm(rv)))
        if np.linalg.norm(rv) < 0.05:
            return round(before, 1), round(before, 1)
        probe = 0.12
        cols = []
        try:
            for k in range(3):
                q0 = quat()
                e = np.zeros(3)
                e[k] = probe
                drv.rotate(e, gripper=grip, max_rad=MAX_STEP_RAD, steps=ROTATE_SUBSTEPS)
                self._refresh_observation()
                cols.append((R.from_quat(quat()) * R.from_quat(q0).inv()).as_rotvec() / probe)
            J = np.stack(cols, axis=1)  # world_rotvec ~= J @ action_rotvec
            if np.linalg.cond(J) > 50:
                raise ValueError("rotation jacobian ill-conditioned")
        except Exception:
            J = np.eye(3)
        rv = residual()
        last = float(np.linalg.norm(rv))
        for _ in range(6):
            if last < 0.05:
                break
            a = np.linalg.solve(J, rv)
            drv.rotate(a, gripper=grip, max_rad=MAX_STEP_RAD, steps=ROTATE_SUBSTEPS)
            self._refresh_observation()
            rv = residual()
            now = float(np.linalg.norm(rv))
            if (
                now > last * 0.95
            ):  # not converging: blocked by structure or at a joint limit, stop rotating
                last = min(last, now)
                break
            last = now
        return round(before, 1), round(float(np.degrees(last)), 1)

    def nudge(
        self, dxyz: Any, gripper: Any = "hold", max_norm: float | None = MAX_STEP_M
    ) -> dict[str, Any]:
        """Relative displacement correction -- the model's only means of moving at deployment.

        The difference from absolute ``move_to`` is fundamental: a relative displacement keeps the pose the policy chose and only offsets it,
        so a small correction most likely stays near the policy's support; absolute relocation sends the arm to poses the policy has never
        seen, which in practice left it unable to take over again (in 25 trials it broke half of the trajectories that would have self-recovered).

        ``max_norm`` clips the displacement norm **server-side**: the budget lives in the interface rather than the prompt, so the model structurally
        cannot escape it. None means no clipping (only for harness calibration experiments).
        """
        self._require_env()
        self._spend_action("nudge")
        d = np.asarray(dxyz, dtype=np.float64).reshape(3)
        n = float(np.linalg.norm(d))
        clipped = False
        if max_norm is not None and n > float(max_norm) > 0:
            d = d / n * float(max_norm)
            clipped = True
        out = self._primitives.move_delta(
            tuple(float(v) for v in d),
            gripper=gripper,
            step_clip=MOVE_TO_STEP_CLIP,
            max_steps=LIFT_MAX_STEPS,
        )
        self._refresh_observation()
        out["requested_norm_m"] = n
        out["applied_norm_m"] = float(np.linalg.norm(d))
        out["clipped"] = clipped
        return self._finish_action(out)

    def move_to(
        self,
        xyz: Sequence[float],
        gripper: float | str | None = "hold",
    ) -> dict[str, Any]:
        """Closed-loop servo to a WORLD xyz. See ``primitives.move_to``.

        ``step_clip`` / ``max_steps`` / ``tol`` are frozen at their former
        defaults (see the module constants). They are controller internals -- a
        robot's servo gains are not a per-command choice -- and leaving them
        tunable meant a recipe mined at one clip was not a recipe at another,
        which makes the grid results incomparable across explorations.
        """
        self._require_env()
        self._spend_action("move_to")
        # End-effector position comes from proprioceptive robot0_eef_pos (on a real robot, forward kinematics from joint encoders),
        # not sim.data.site_xpos -- the latter is internal simulator state. The two are numerically equivalent.
        # The per-action translation limit is MAX_STEP_M, with one exception: when the target lies within ANCHOR_TOL_M
        # of "a point the end effector visited this episode", it is lifted to RECALL_MAX_M.
        #
        # Why the exception: human review kept pointing at the same thing -- what needs fixing is the moment of the "first miss":
        # reach a bit lower, shift a bit left. But after an empty grasp the policy pulls the hand back 30-40 cm,
        # and a 5 cm per-step limit times 8 actions does not cover half that distance, so every intervention was spent on the long
        # trip and never reached the spot to fix. In round two, 12 of 15 interventions used the full budget and were still 10+ cm short.
        #
        # Why not a "return to last landing point" primitive: the coordinates at the empty grasp were themselves wrong,
        # so returning exactly to that wrong point is pointless; the path back should also be chosen by the model (pressing down from
        # above-side rather than sliding along the counter, which knocks over the neighboring container). So what is lifted is the allowance, not an action:
        # target point, approach direction and number of steps are all written by the model.
        # Anchors can only be places the arm actually reached, so this retraces the path rather than teleporting.
        target = np.asarray(xyz, dtype=np.float64).reshape(3)
        cur = np.asarray(self._obs_value("robot0_eef_pos"), dtype=np.float64)
        delta = target - cur
        dist = float(np.linalg.norm(delta))
        anchors = [np.asarray(w["xyz"], dtype=np.float64) for w in self._waypoints]
        anchors += [np.asarray(e["eef"], dtype=np.float64) for e in self._grasp_events]
        near = min((float(np.linalg.norm(target - a)) for a in anchors), default=float("inf"))
        # no method-level truncation of a move_to (user rule: the server may not cut a move short);
        # the free allowance is a safety bound only. Short-range fixtures keep their 6 cm limit in _repair_gate_check.
        allowance = RECALL_MAX_M if near <= ANCHOR_TOL_M else MOVE_TO_FREE_MAX_M
        clipped_to = None
        if dist > allowance:
            target = cur + delta / dist * allowance
            clipped_to = round(allowance, 4)
        result = self._primitive_driver().move_to(
            np.asarray(target, dtype=np.float64),
            gripper=gripper,
            step_clip=MOVE_TO_STEP_CLIP,
            max_steps=_servo_steps(
                float(np.linalg.norm(np.asarray(target) - cur)),
                MOVE_TO_MAX_STEPS * (3 if allowance > MAX_STEP_M else 1),
            ),
            tol=MOVE_TO_TOL,
        )
        return self._finish_action(
            {
                **result,
                "step_count": int(self._step_count),
                "requested_dist_m": round(dist, 4),
                "clipped_to_m": clipped_to,
                "allowance_m": round(allowance, 3),
                "nearest_visited_point_m": (None if near == float("inf") else round(near, 3)),
            }
        )

    def lift(
        self,
        dz: float,
        gripper: float | str | None = "hold",
    ) -> dict[str, Any]:
        """Move along world z by ``dz``. Servo tuning frozen, as for ``move_to``."""
        self._require_env()
        self._spend_action("lift")
        dz = float(np.clip(float(dz), -MAX_STEP_M, MAX_STEP_M))
        result = self._primitive_driver().lift(
            float(dz),
            gripper=gripper,
            step_clip=LIFT_STEP_CLIP,
            max_steps=LIFT_MAX_STEPS,
        )
        return self._finish_action({**result, "step_count": int(self._step_count)})

    def rotate(self, drot: Any, gripper: Any = "hold") -> dict[str, Any]:
        """Wrist rotation -- the 3 rotational DoF the policy has; the exploration side now has them too.

        The action vector is [dpos(3), drot(3), gripper, base(4), mode]; the policy fills all 6 arm DoF every step,
        while this primitive used to write only dpos, leaving the exploration side a notch weaker than what it is meant to correct
        (it could see an object was askew but had no tool to straighten it). Magnitude is clipped server-side, like translation.
        """
        self._require_env()
        self._spend_action("rotate")
        out = self._primitive_driver().rotate(
            np.asarray(drot, dtype=np.float64),
            gripper=gripper,
            max_rad=MAX_STEP_RAD,
            steps=ROTATE_SUBSTEPS,
        )
        self._refresh_observation()
        return self._finish_action({**out, "step_count": int(self._step_count)})

    def move_base(self, cmd: Any, steps: int = 6) -> dict[str, Any]:
        """Drive the mobile base: [forward/back, left/right, turn, lift], each clipped to +/-BASE_MAX_CMD, at most BASE_MAX_STEPS steps.

        The policy (pi0.5, natively 12-D) moves the base, so the VLM's action set must be just as wide.
        Magnitude and step count are clipped server-side, as for the arm.
        """
        self._require_env()
        self._spend_action("move_base")
        c = np.clip(np.asarray(cmd, dtype=np.float64).reshape(4), -BASE_MAX_CMD, BASE_MAX_CMD)
        n = int(np.clip(int(steps), 1, BASE_MAX_STEPS))
        out = self._primitive_driver().move_base(c, steps=n)
        self._refresh_observation()
        return self._finish_action({**out, "step_count": int(self._step_count)})

    def gripper(self, action: str = "close") -> dict[str, Any]:
        """Explicitly drive the fingers. ``action`` is "open" or "close".

        Note this is the EXPLICIT override path of ``_resolve_grip``: a sustained
        close command keeps driving the fingers shut, which is what you want to
        take a grasp but NOT what you want while carrying (that is what the
        ``gripper="hold"`` default of move_to/lift is for).
        """
        self._require_env()
        self._spend_action("gripper")
        driver = self._primitive_driver()
        if action == "open":
            result = driver.open_gripper(steps=GRIPPER_STEPS)
        elif action == "close":
            result = driver.close_gripper(steps=GRIPPER_STEPS)
        else:
            raise ValueError(f"gripper action must be 'open' or 'close', got {action!r}")
        return self._finish_action(
            {**result, "action": action, "step_count": int(self._step_count)}
        )
