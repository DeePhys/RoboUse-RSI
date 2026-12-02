"""Native robotwin motion; runtime supplies execution budgets and method-policy hooks."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from robouse_rsi.config.control.robotwin import (
    _SIDES,
    AIM_WINDUP_M,
    CONTROL_POINT,
    FINE_MAX_STEPS,
    FINE_TOL,
    GRIP_EMPTY_NORM,
    GRIPPER_STEPS,
    MAX_STEP_M,
    MAX_STEP_RAD,
    MAX_TOTAL_M,
    MOTION_MODE,
    MOVE_TO_MAX_STEPS,
    MOVE_TO_STEP_CLIP,
    MOVE_TO_TOL,
    NEAR_MIN_FRAC,
    NEAR_TOL,
    OVERSHOOT_RATIO,
    PATH_OK_M,
    PATH_OK_RAD,
    PATH_SETTLE,
    PATH_SUBSTEPS,
    ROT_TOL,
    TCP_OFFSET_M,
)
from robouse_rsi.core.errors import PrimitiveExecutionError
from robouse_rsi.utils.geometry import (
    _quat_geodesic_rad,
    _quat_mul,
    _quat_normalize,
    _quat_to_matrix,
    _rotvec_to_quat,
)


def _tcp_from_ee(pose: Sequence[float]) -> np.ndarray:
    """endpose [xyz, wxyz] -> TCP pose (same orientation)."""
    pose = np.asarray(pose, dtype=np.float64).reshape(-1)
    rot = _quat_to_matrix(pose[3:7])
    return np.concatenate([pose[:3] + rot[:, 0] * TCP_OFFSET_M, pose[3:7]])


def _ee_from_tcp(pose: Sequence[float]) -> np.ndarray:
    pose = np.asarray(pose, dtype=np.float64).reshape(-1)
    rot = _quat_to_matrix(pose[3:7])
    return np.concatenate([pose[:3] - rot[:, 0] * TCP_OFFSET_M, pose[3:7]])


class RoboTwinControlMixin:
    """Physical controls composed by the runtime host with explicit policy hooks."""

    def _robot(self):
        return self._require_env().robot

    def _active_arm(self) -> str:
        """Which hand is doing the work -- measured from the policy's own
        recent per-arm Cartesian travel (``_act_log[*].moved_cm``), not
        assumed.  RoboTwin tasks like adjust_bottle pick the arm per seed."""
        travel = {"left": 0.0, "right": 0.0}
        for entry in (getattr(self, "_act_log", None) or [])[-12:]:
            moved = entry.get("moved_cm") or []
            if len(moved) != 2:
                continue
            travel["left"] += float(moved[0] or 0.0)
            travel["right"] += float(moved[1] or 0.0)
        if max(travel.values()) <= 0.0:
            return self._default_arm
        return "left" if travel["left"] > travel["right"] else "right"

    def _side(self, arm: str | None) -> str:
        side = str(arm or self._active_arm()).lower()
        if side not in _SIDES:
            raise PrimitiveExecutionError(f"arm must be 'left' or 'right', got {arm!r}")
        return side

    def _endpose(self, side: str) -> np.ndarray:
        """RoboTwin's native endpose (world, xyz + wxyz) -- planner convention."""
        return np.asarray(self._require_env().get_arm_pose(side), dtype=np.float64).reshape(-1)

    def _ee_pose(self, side: str, obs: Mapping[str, Any] | None = None) -> np.ndarray:
        """Current world pose of the CONTROL POINT of one arm: [x,y,z,qw,qx,qy,qz].

        Read from the articulation directly (``obs`` is accepted for
        signature compatibility and ignored): cheap, and never stale -- the
        observation dict is only refreshed by a camera render.
        """
        ee = self._endpose(side)
        return _tcp_from_ee(ee) if CONTROL_POINT == "tcp" else ee

    def _to_planner_pose(self, pose: np.ndarray) -> np.ndarray:
        """Control-point pose -> the endpose the planner consumes."""
        return _ee_from_tcp(pose) if CONTROL_POINT == "tcp" else np.asarray(pose, dtype=np.float64)

    def _logged_pose(self, pose: Sequence[float]) -> np.ndarray:
        """An ``_act_log`` pose -> control-point pose."""
        pose = np.asarray(pose, dtype=np.float64).reshape(-1)
        src = str(getattr(self, "ACT_LOG_POSE_POINT", "ee")).lower()
        if pose.shape[0] >= 7 and src != CONTROL_POINT:
            return _tcp_from_ee(pose) if CONTROL_POINT == "tcp" else _ee_from_tcp(pose)
        return pose

    def _finger_joint(self, side: str):
        robot = self._robot()
        return (robot.left_gripper if side == "left" else robot.right_gripper)[0][0]

    def _grip_norm(self, side: str, obs: Mapping[str, Any] | None = None) -> float:
        """MEASURED finger opening, 0 = fingers met, 1 = fully open.

        Normalised by the finger joint's own limits (aloha: [0, 0.04765] m),
        not ``gripper_scale`` ([-0.01, 0.045]): the command range extends past
        the physical stop, so a fully shut empty hand would read 0.18 there.
        """
        robot = self._robot()
        entity = robot.left_entity if side == "left" else robot.right_entity
        joint = self._finger_joint(side)
        joints = entity.get_active_joints()
        idx = [j.get_name() for j in joints].index(joint.get_name())
        q = float(entity.get_qpos()[idx])
        lo, hi = (
            float(v) for v in np.asarray(joint.get_limits(), dtype=np.float64).reshape(-1)[:2]
        )
        if hi - lo < 1e-9:
            return 0.0
        return float(np.clip((q - lo) / (hi - lo), 0.0, 1.0))

    def _grip_cmd(self, side: str) -> float:
        """The COMMANDED gripper value (what ``hold`` keeps)."""
        robot = self._robot()
        return float(robot.left_gripper_val if side == "left" else robot.right_gripper_val)

    def _arm_targets(self, side: str) -> np.ndarray:
        """The arm's current joint DRIVE TARGETS (6), what take_action starts from."""
        robot = self._robot()
        js = robot.get_left_arm_jointState() if side == "left" else robot.get_right_arm_jointState()
        return np.asarray(js[:-1], dtype=np.float64)

    def _joint_action(
        self,
        *,
        left_arm: Sequence[float],
        left_grip: float,
        right_arm: Sequence[float],
        right_grip: float,
    ) -> np.ndarray:
        """One 14-dim qpos action: left 6 + left grip + right 6 + right grip."""
        return np.concatenate(
            [
                np.asarray(left_arm, dtype=np.float64).reshape(-1),
                [float(np.clip(left_grip, 0.0, 1.0))],
                np.asarray(right_arm, dtype=np.float64).reshape(-1),
                [float(np.clip(right_grip, 0.0, 1.0))],
            ]
        )

    def _hold_action(self, overrides: Mapping[str, Any] | None = None) -> np.ndarray:
        """Hold both arms at their drive targets and grippers at their commands."""
        arms = {s: self._arm_targets(s) for s in _SIDES}
        grips = {s: self._grip_cmd(s) for s in _SIDES}
        for key, value in (overrides or {}).items():
            side, what = key.split("_", 1)
            (arms if what == "arm" else grips)[side] = value
        return self._joint_action(
            left_arm=arms["left"],
            left_grip=grips["left"],
            right_arm=arms["right"],
            right_grip=grips["right"],
        )

    def _solve_ik(self, side: str, target_pose: np.ndarray) -> np.ndarray | None:
        """cuRobo (the robot's own planner) for one arm, world frame.

        ``target_pose`` is a CONTROL-POINT pose.  Plans from the arm's current
        qpos, so successive servo steps stay on one IK branch.  ``None`` = no
        solution.
        """
        robot = self._robot()
        planner_pose = self._to_planner_pose(np.asarray(target_pose, dtype=np.float64))
        plan = robot.left_plan_path if side == "left" else robot.right_plan_path
        try:
            result = plan([float(v) for v in planner_pose])
        except Exception as exc:  # cuRobo raises on malformed / unreachable input
            self._ik_failures += 1
            self._last_ik_error = f"{type(exc).__name__}: {exc}"
            return None
        if not isinstance(result, Mapping) or result.get("status") != "Success":
            self._ik_failures += 1
            return None
        pos = np.asarray(result["position"], dtype=np.float64)
        if pos.ndim != 2 or pos.shape[0] == 0:
            self._ik_failures += 1
            return None
        return pos[-1].reshape(-1)

    def _episode_over(self) -> bool:
        env = self._require_env()
        if bool(getattr(env, "eval_success", False)):
            return True
        lim = getattr(env, "step_lim", None)
        return lim is not None and int(env.take_action_cnt) >= int(lim)

    def _servo_to(
        self,
        side: str,
        target_xyz: np.ndarray,
        target_quat: np.ndarray | None,
        grip: float,
        *,
        max_steps: int = MOVE_TO_MAX_STEPS,
        tol: float = MOVE_TO_TOL,
        fine: bool = True,
    ) -> dict[str, Any]:
        """Incremental cuRobo servo of one arm's control point to a world pose.

        ``fine=False`` (an intermediate waypoint of a segmented move) accepts
        arrival inside ``tol`` without the FINE_TOL correction steps.

        One ``take_action`` per iteration, each asking for at most
        ``MOVE_TO_STEP_CLIP`` of travel, re-measuring in between.  Stops on
        arrival, iteration cap, planner failure, non-convergence (the only
        contact detector available -- there is no wrist F/T), or episode end.
        """
        target_xyz = np.asarray(target_xyz, dtype=np.float64).reshape(3)
        start = self._ee_pose(side)
        requested = float(np.linalg.norm(target_xyz - start[:3]))
        goal_quat = (
            _quat_normalize(target_quat) if target_quat is not None else _quat_normalize(start[3:])
        )
        other = "left" if side == "right" else "right"

        travelled = 0.0
        last_dist = requested
        stalled = 0
        reason = "arrived"
        steps = 0
        fine_steps = 0
        aim = None  # integral aim point: cancels the planner's fixed landing bias
        for _ in range(int(max_steps)):
            cur = self._ee_pose(side)
            delta = target_xyz - cur[:3]
            dist = float(np.linalg.norm(delta))
            rot_err = _quat_geodesic_rad(goal_quat, cur[3:])
            # At least one control step: the gripper command rides on it.
            if (
                steps > 0
                and rot_err <= ROT_TOL
                and (
                    dist <= min(tol, FINE_TOL)
                    or (dist <= tol and (fine_steps >= FINE_MAX_STEPS or not fine))
                )
            ):
                reason = "arrived"
                break
            if steps > 0 and dist <= tol:
                fine_steps += 1
            step = delta if dist <= MOVE_TO_STEP_CLIP else delta * (MOVE_TO_STEP_CLIP / dist)
            aim = (cur[:3] if aim is None else aim) + step
            lead = aim - cur[:3]
            lead_n = float(np.linalg.norm(lead))
            cap = MOVE_TO_STEP_CLIP + AIM_WINDUP_M
            if lead_n > cap:
                aim = cur[:3] + lead * (cap / lead_n)
            joints = self._solve_ik(side, np.concatenate([aim, goal_quat]))
            if joints is None:
                reason = "ik_failed"
                break
            self._sim_action(
                self._hold_action(
                    {
                        f"{side}_arm": joints,
                        f"{side}_grip": grip,
                        f"{other}_grip": self._grip_cmd(other),
                    }
                )
            )
            steps += 1
            after = self._ee_pose(side)
            travelled += float(np.linalg.norm(after[:3] - cur[:3]))
            new_dist = float(np.linalg.norm(target_xyz - after[:3]))
            new_rot = _quat_geodesic_rad(goal_quat, after[3:])
            if new_dist > last_dist - 1e-4 and not (new_dist <= tol and new_rot <= ROT_TOL):
                stalled += 1
                if stalled >= 3:
                    reason = "stalled"
                    break
            else:
                stalled = 0
            last_dist = new_dist
            if self._episode_over():
                reason = "episode_end"
                break
        else:
            reason = "step_cap"

        final = self._ee_pose(side)
        final_dist = float(np.linalg.norm(target_xyz - final[:3]))
        if reason == "step_cap" and final_dist <= tol:
            reason = "arrived"
        if (
            reason in ("stalled", "step_cap")
            and final_dist <= NEAR_TOL
            and requested > 1e-4
            and travelled >= NEAR_MIN_FRAC * requested
        ):
            reason = "arrived_near"
        ok = (final_dist <= tol and reason == "arrived") or reason == "arrived_near"
        overshot = requested > 1e-4 and travelled > OVERSHOOT_RATIO * requested
        out = {
            "ok": bool(ok),
            "arm": side,
            "control_point": CONTROL_POINT,
            "requested_dist_m": round(requested, 4),
            "final_dist_m": round(final_dist, 4),
            "travelled_m": round(travelled, 4),
            "control_steps": int(steps),
            "servo_stop": reason,
            "overshoot": bool(overshot),
            "eef": [round(float(v), 4) for v in final[:3]],
            "quat": [round(float(v), 4) for v in final[3:]],
            "rot_err_deg": round(float(np.degrees(_quat_geodesic_rad(goal_quat, final[3:]))), 1),
        }
        if reason == "episode_end" and bool(getattr(self._require_env(), "eval_success", False)):
            out["task_success_latched"] = True
        if not ok:
            self._cartesian_blocked = True
            self._window_faults += 1
        return out

    @staticmethod
    def _n_segments(dist: float) -> int:
        return max(1, int(math.ceil(float(dist) / MAX_STEP_M - 1e-9)))

    def _segmented_servo(
        self, side: str, target_xyz: np.ndarray, target_quat: np.ndarray | None, grip: float
    ) -> dict[str, Any]:
        """``_servo_to`` along a straight line in segments of at most
        ``MAX_STEP_M``; the last one lands on ``target_xyz`` with the fine
        correction.  Stops at the first segment that does not arrive."""
        target_xyz = np.asarray(target_xyz, dtype=np.float64).reshape(3)
        start = self._ee_pose(side)[:3]
        vec = target_xyz - start
        requested = float(np.linalg.norm(vec))
        n = self._n_segments(requested)
        travelled = 0.0
        steps = 0
        seg_overshoot = False
        done = 0
        out: dict[str, Any] = {}
        for k in range(1, n + 1):
            last = k == n
            waypoint = target_xyz if last else start + vec * (k / n)
            out = self._servo_to(side, waypoint, target_quat, grip, fine=last)
            travelled += float(out["travelled_m"])
            steps += int(out["control_steps"])
            seg_overshoot = seg_overshoot or bool(out["overshoot"])
            done = k
            if not out["ok"]:
                break
        final_dist = float(np.linalg.norm(target_xyz - self._ee_pose(side)[:3]))
        out.update(
            {
                "requested_dist_m": round(requested, 4),
                "final_dist_m": round(final_dist, 4),
                "travelled_m": round(travelled, 4),
                "control_steps": int(steps),
                "overshoot": bool(
                    seg_overshoot or (requested > 1e-4 and travelled > OVERSHOOT_RATIO * requested)
                ),
                "segments": int(n),
                "segments_done": int(done),
            }
        )
        return out

    def _plan_full_path(self, side: str, target_pose: np.ndarray) -> np.ndarray | None:
        """One cuRobo plan for one arm (world control-point pose) -> the whole joint path."""
        robot = self._robot()
        planner_pose = self._to_planner_pose(np.asarray(target_pose, dtype=np.float64))
        plan = robot.left_plan_path if side == "left" else robot.right_plan_path
        try:
            result = plan([float(v) for v in planner_pose])
        except Exception as exc:
            self._ik_failures += 1
            self._last_ik_error = f"{type(exc).__name__}: {exc}"
            return None
        if not isinstance(result, Mapping) or result.get("status") != "Success":
            self._ik_failures += 1
            return None
        pos = np.asarray(result["position"], dtype=np.float64)
        if pos.ndim != 2 or pos.shape[0] == 0:
            self._ik_failures += 1
            return None
        return pos

    @staticmethod
    def _subsample(path: np.ndarray, k: int) -> np.ndarray:
        if k >= 1 and len(path) > k:
            return path[np.linspace(0, len(path) - 1, k).astype(int)]
        return path

    def _path_move(
        self, side: str, target_xyz: np.ndarray, target_quat: np.ndarray | None, grip: float
    ) -> dict[str, Any]:
        """RPent-style move: plan once, run the whole path, report where the hand ended up."""
        target_xyz = np.asarray(target_xyz, dtype=np.float64).reshape(3)
        start = self._ee_pose(side)
        requested = float(np.linalg.norm(target_xyz - start[:3]))
        goal_quat = (
            _quat_normalize(target_quat) if target_quat is not None else _quat_normalize(start[3:])
        )
        other = "left" if side == "right" else "right"
        path = self._plan_full_path(side, np.concatenate([target_xyz, goal_quat]))
        reason, steps = "arrived", 0
        if path is None:
            reason = "plan_failed"
        else:
            for q in self._subsample(path, PATH_SUBSTEPS):
                self._sim_action(
                    self._hold_action(
                        {
                            f"{side}_arm": q.reshape(-1),
                            f"{side}_grip": grip,
                            f"{other}_grip": self._grip_cmd(other),
                        }
                    )
                )
                steps += 1
                if self._episode_over():
                    reason = "episode_end"
                    break
        if reason == "arrived" and path is not None:
            # the PD loop lags the last waypoint: hold it until the hand stops moving (<= PATH_SETTLE)
            last = path[-1].reshape(-1)
            prev = self._ee_pose(side)[:3]
            for _ in range(PATH_SETTLE):
                self._sim_action(
                    self._hold_action(
                        {
                            f"{side}_arm": last,
                            f"{side}_grip": grip,
                            f"{other}_grip": self._grip_cmd(other),
                        }
                    )
                )
                steps += 1
                if self._episode_over():
                    reason = "episode_end"
                    break
                now = self._ee_pose(side)[:3]
                if float(np.linalg.norm(now - prev)) < 0.002:
                    break
                prev = now
        final = self._ee_pose(side)
        final_dist = float(np.linalg.norm(target_xyz - final[:3]))
        rot = _quat_geodesic_rad(goal_quat, final[3:])
        travelled = float(np.linalg.norm(final[:3] - start[:3]))
        if reason == "arrived" and not (final_dist <= PATH_OK_M and rot <= PATH_OK_RAD):
            reason = "residual"
        out = {
            "ok": reason in ("arrived", "episode_end") and final_dist <= PATH_OK_M,
            "arm": side,
            "control_point": CONTROL_POINT,
            "motion": "path",
            "requested_dist_m": round(requested, 4),
            "final_dist_m": round(final_dist, 4),
            "travelled_m": round(travelled, 4),
            "control_steps": int(steps),
            "servo_stop": reason,
            "overshoot": False,
            "eef": [round(float(v), 4) for v in final[:3]],
            "quat": [round(float(v), 4) for v in final[3:]],
            "rot_err_deg": round(float(np.degrees(rot)), 1),
        }
        if reason == "episode_end" and bool(getattr(self._require_env(), "eval_success", False)):
            out["task_success_latched"] = True
        return out

    def _path_move_both(
        self, targets: Mapping[str, np.ndarray], grips: Mapping[str, float]
    ) -> dict[str, Any]:
        """Both arms: one plan each, executed in lockstep (both paths resampled to one length)."""
        start = {s: self._ee_pose(s) for s in _SIDES}
        paths, failed = {}, []
        for s, xyz in targets.items():
            p = self._plan_full_path(
                s,
                np.concatenate([np.asarray(xyz, dtype=np.float64), _quat_normalize(start[s][3:])]),
            )
            if p is None:
                failed.append(s)
            else:
                paths[s] = p
        steps, reason = 0, "arrived" if not failed else "plan_failed"
        if not failed:
            k = min(PATH_SUBSTEPS, max(len(p) for p in paths.values()))
            res = {s: p[np.linspace(0, len(p) - 1, k).astype(int)] for s, p in paths.items()}
            for i in range(k):
                parts = {f"{s}_arm": res[s][i].reshape(-1) for s in res}
                parts.update({f"{s}_grip": float(grips[s]) for s in _SIDES})
                self._sim_action(self._hold_action(parts))
                steps += 1
                if self._episode_over():
                    reason = "episode_end"
                    break
        final = {s: self._ee_pose(s) for s in _SIDES}
        per = {}
        for s, xyz in targets.items():
            fd = float(np.linalg.norm(np.asarray(xyz) - final[s][:3]))
            per[s] = {
                "final_dist_m": round(fd, 4),
                "travelled_m": round(float(np.linalg.norm(final[s][:3] - start[s][:3])), 4),
                "eef": [round(float(v), 4) for v in final[s][:3]],
            }
        worst = max(v["final_dist_m"] for v in per.values())
        if reason == "arrived" and worst > PATH_OK_M:
            reason = "residual"
        return {
            "ok": reason in ("arrived", "episode_end") and worst <= PATH_OK_M,
            "motion": "path",
            "servo_stop": reason,
            "control_steps": int(steps),
            "per_arm": per,
            "overshoot": False,
            "plan_failed_arms": failed,
        }

    def _servo_both(
        self,
        targets: Mapping[str, np.ndarray],
        grips: Mapping[str, float],
        *,
        max_steps: int = MOVE_TO_MAX_STEPS,
        tol: float = MOVE_TO_TOL,
        fine: bool = True,
    ) -> dict[str, Any]:
        """Servo BOTH control points in the same control steps.

        Each iteration asks every moving arm for the same FRACTION of its
        remaining way (the longer way advances ``MOVE_TO_STEP_CLIP``), so two
        hands given the same displacement move in lockstep and keep their
        relative offset -- a jointly held object is carried, not torn.  Each
        arm keeps its own integral aim (the planner's per-arm landing bias) and
        its own wrist orientation.  Arms not in ``targets`` hold their drive
        targets.  Same stop vocabulary as ``_servo_to``.
        """
        sides = [s for s in _SIDES if s in targets]
        tgt = {s: np.asarray(targets[s], dtype=np.float64).reshape(3) for s in sides}
        start = {s: self._ee_pose(s) for s in _SIDES}
        quat = {s: _quat_normalize(start[s][3:]) for s in sides}
        requested = {s: float(np.linalg.norm(tgt[s] - start[s][:3])) for s in sides}
        travelled = dict.fromkeys(sides, 0.0)
        aim: dict[str, Any] = dict.fromkeys(sides)
        last_dist = max(requested.values()) if sides else 0.0
        stalled = 0
        steps = 0
        fine_steps = 0
        reason, failed_arm = "arrived", None
        for _ in range(int(max_steps)):
            cur = {s: self._ee_pose(s) for s in sides}
            delta = {s: tgt[s] - cur[s][:3] for s in sides}
            dist = {s: float(np.linalg.norm(delta[s])) for s in sides}
            dmax = max(dist.values())
            rot_ok = all(_quat_geodesic_rad(quat[s], cur[s][3:]) <= ROT_TOL for s in sides)
            if (
                steps > 0
                and rot_ok
                and (
                    dmax <= min(tol, FINE_TOL)
                    or (dmax <= tol and (fine_steps >= FINE_MAX_STEPS or not fine))
                )
            ):
                reason = "arrived"
                break
            if steps > 0 and dmax <= tol:
                fine_steps += 1
            scale = 1.0 if dmax <= MOVE_TO_STEP_CLIP else MOVE_TO_STEP_CLIP / dmax
            joints: dict[str, np.ndarray] = {}
            for s in sides:
                a = (cur[s][:3] if aim[s] is None else aim[s]) + delta[s] * scale
                lead = a - cur[s][:3]
                lead_n = float(np.linalg.norm(lead))
                cap = MOVE_TO_STEP_CLIP + AIM_WINDUP_M
                if lead_n > cap:
                    a = cur[s][:3] + lead * (cap / lead_n)
                aim[s] = a
                j = self._solve_ik(s, np.concatenate([a, quat[s]]))
                if j is None:
                    failed_arm = s
                    break
                joints[s] = j
            if failed_arm is not None:
                reason = "ik_failed"
                break
            overrides: dict[str, Any] = {f"{s}_arm": joints[s] for s in sides}
            overrides.update({f"{s}_grip": float(grips.get(s, self._grip_cmd(s))) for s in _SIDES})
            self._sim_action(self._hold_action(overrides))
            steps += 1
            after = {s: self._ee_pose(s) for s in sides}
            for s in sides:
                travelled[s] += float(np.linalg.norm(after[s][:3] - cur[s][:3]))
            new_dist = max(float(np.linalg.norm(tgt[s] - after[s][:3])) for s in sides)
            new_rot_ok = all(_quat_geodesic_rad(quat[s], after[s][3:]) <= ROT_TOL for s in sides)
            if new_dist > last_dist - 1e-4 and not (new_dist <= tol and new_rot_ok):
                stalled += 1
                if stalled >= 3:
                    reason = "stalled"
                    break
            else:
                stalled = 0
            last_dist = new_dist
            if self._episode_over():
                reason = "episode_end"
                break
        else:
            reason = "step_cap"

        final = {s: self._ee_pose(s) for s in _SIDES}
        final_dist = {s: float(np.linalg.norm(tgt[s] - final[s][:3])) for s in sides}
        fmax = max(final_dist.values()) if sides else 0.0
        if reason == "step_cap" and fmax <= tol:
            reason = "arrived"
        if (
            reason in ("stalled", "step_cap")
            and sides
            and fmax <= NEAR_TOL
            and all(
                requested[s] <= 1e-4 or travelled[s] >= NEAR_MIN_FRAC * requested[s] for s in sides
            )
        ):
            reason = "arrived_near"  # same rule as _servo_to
        ok = (fmax <= tol and reason == "arrived") or reason == "arrived_near"
        overshot = any(
            requested[s] > 1e-4 and travelled[s] > OVERSHOOT_RATIO * requested[s] for s in sides
        )
        off0 = start["right"][:3] - start["left"][:3]
        off1 = final["right"][:3] - final["left"][:3]
        out: dict[str, Any] = {
            "ok": bool(ok),
            "arm": "both",
            "moving_arms": list(sides),
            "control_point": CONTROL_POINT,
            "requested_dist_m": round(max(requested.values()) if sides else 0.0, 4),
            "final_dist_m": round(fmax, 4),
            "travelled_m": round(max(travelled.values()) if sides else 0.0, 4),
            "control_steps": int(steps),
            "servo_stop": reason,
            "overshoot": bool(overshot),
            "eef": {s: [round(float(v), 4) for v in final[s][:3]] for s in _SIDES},
            "per_arm": {
                s: {
                    "requested_dist_m": round(requested[s], 4),
                    "final_dist_m": round(final_dist[s], 4),
                    "travelled_m": round(travelled[s], 4),
                    "rot_err_deg": round(
                        float(np.degrees(_quat_geodesic_rad(quat[s], final[s][3:]))), 1
                    ),
                }
                for s in sides
            },
            # Change of the right-minus-left hand offset (metres): ~0 when the
            # hands moved together, as they must for a jointly held object.
            "hand_offset_drift_m": round(float(np.linalg.norm(off1 - off0)), 4),
        }
        if failed_arm is not None:
            out["failed_arm"] = failed_arm
        if reason == "episode_end" and bool(getattr(self._require_env(), "eval_success", False)):
            out["task_success_latched"] = True
        if not ok:
            self._cartesian_blocked = True
            self._window_faults += 1
        return out

    def _grip_for(self, side: str, gripper: Any, obs: Mapping[str, Any] | None = None) -> float:
        """A plan's ``gripper`` field -> normalised COMMAND (1 open, 0 shut).

        ``hold`` keeps the current COMMAND.  A NUMBER is RoboCasa's OSC
        convention (-1 open, +1 close, 0 hold) and is INVERTED into RoboTwin's
        channel, never clamped (clamping +1 would leave the fingers open when
        the model asked for a grasp).
        """
        if gripper is None or gripper == "hold":
            return self._grip_cmd(side)
        if isinstance(gripper, str):
            key = gripper.lower()
            if key in ("open", "release"):
                return 1.0
            if key in ("close", "grasp", "shut"):
                return 0.0
            raise PrimitiveExecutionError(f"gripper must be hold/open/close, got {gripper!r}")
        value = float(gripper)
        if value < 0.0:
            return 1.0
        if value > 0.0:
            return 0.0
        return self._grip_cmd(side)

    def move_to(
        self, xyz: Any, gripper: Any = "hold", arm: str | None = None, quat: Any = None
    ) -> dict[str, Any]:
        """Servo the control point to a WORLD position (metres), wrist held or as given (wxyz).

        Up to ``MAX_TOTAL_M`` of travel runs as consecutive ``MAX_STEP_M``
        segments; only a longer request (to a point the arm has not visited)
        is clipped to ``MAX_TOTAL_M``."""
        self._require_cartesian()
        side = self._side(arm)
        target = np.asarray(xyz, dtype=np.float64).reshape(-1)
        if target.shape[0] != 3:
            raise PrimitiveExecutionError("xyz must be 3 numbers (world metres)")
        self._spend_action("move_to")
        cur = self._ee_pose(side)
        dist = float(np.linalg.norm(target - cur[:3]))
        clipped = False
        if dist > MAX_TOTAL_M and not self._is_visited(side, target):
            target = cur[:3] + (target - cur[:3]) * (MAX_TOTAL_M / dist)
            clipped = True
        _q = _quat_normalize(np.asarray(quat, dtype=np.float64)) if quat is not None else None
        out = (
            self._path_move(side, target, _q, self._grip_for(side, gripper))
            if MOTION_MODE == "path"
            else self._segmented_servo(side, target, _q, self._grip_for(side, gripper))
        )
        out["clipped"] = clipped
        if clipped:
            out["asked_dist_m"] = round(dist, 4)
            out["clipped_to_m"] = round(MAX_TOTAL_M, 4)
        return out

    def nudge(
        self,
        dxyz: Any,
        gripper: Any = "hold",
        arm: str | None = None,
        max_norm: float | None = MAX_TOTAL_M,
    ) -> dict[str, Any]:
        """Relative move of the control point (world metres), segmented like
        ``move_to``; clipped only beyond ``max_norm`` (default MAX_TOTAL_M)."""
        self._require_cartesian()
        side = self._side(arm)
        delta = np.asarray(dxyz, dtype=np.float64).reshape(-1)
        if delta.shape[0] != 3:
            raise PrimitiveExecutionError("dxyz must be 3 numbers (metres)")
        norm = float(np.linalg.norm(delta))
        clipped = False
        if max_norm and norm > float(max_norm):
            delta = delta * (float(max_norm) / norm)
            clipped = True
        self._spend_action("nudge")
        cur = self._ee_pose(side)
        out = (
            self._path_move(side, cur[:3] + delta, None, self._grip_for(side, gripper))
            if MOTION_MODE == "path"
            else self._segmented_servo(side, cur[:3] + delta, None, self._grip_for(side, gripper))
        )
        out["clipped"] = clipped
        if clipped:
            out["asked_dist_m"] = round(norm, 4)
            out["clipped_to_m"] = round(float(max_norm), 4)
        out["dxyz"] = [round(float(v), 4) for v in delta]
        return out

    def lift(self, dz: float, gripper: Any = "hold", arm: str | None = None) -> dict[str, Any]:
        return self.nudge([0.0, 0.0, float(dz)], gripper=gripper, arm=arm)

    def _both_spec(self, side: str, spec: Any, cur: np.ndarray) -> np.ndarray:
        """One arm's part of a move_both: ``{"xyz": [..]}`` (world) or
        ``{"dxyz": [..]}`` (relative) -> world target of the control point."""
        if not isinstance(spec, Mapping) or (("xyz" in spec) == ("dxyz" in spec)):
            raise PrimitiveExecutionError(
                f'move_both "{side}" must be an object with exactly one of "xyz" (world metres) '
                f'or "dxyz" (metres, relative), got {spec!r}'
            )
        key = "xyz" if "xyz" in spec else "dxyz"
        try:
            vec = np.asarray(spec[key], dtype=np.float64).reshape(-1)
        except Exception:
            vec = np.zeros(0)
        if vec.shape[0] != 3 or not np.all(np.isfinite(vec)):
            raise PrimitiveExecutionError(f'move_both "{side}".{key} must be 3 numbers (metres)')
        return vec.copy() if key == "xyz" else cur[:3] + vec

    def move_both(
        self,
        left: Any = None,
        right: Any = None,
        gripper_left: Any = "hold",
        gripper_right: Any = "hold",
    ) -> dict[str, Any]:
        """Servo BOTH hands together, in the same control steps.

        ``left`` / ``right``: ``{"xyz": [x, y, z]}`` or ``{"dxyz": [dx, dy, dz]}``
        (an omitted side holds still).  The same dxyz for both hands keeps
        their relative offset, so an object held in both is carried, not torn.
        Longer than ``MAX_STEP_M`` runs in segments; the longer hand's travel
        beyond ``MAX_TOTAL_M`` clips both hands by the same factor.  One
        model action; repair control steps do not spend the policy's step
        limit."""
        self._require_cartesian()
        if left is None and right is None:
            raise PrimitiveExecutionError('move_both needs "left" and/or "right"')
        cur = {s: self._ee_pose(s) for s in _SIDES}
        targets = {
            s: self._both_spec(s, spec, cur[s])
            for s, spec in (("left", left), ("right", right))
            if spec is not None
        }
        grips = {
            "left": self._grip_for("left", gripper_left),
            "right": self._grip_for("right", gripper_right),
        }
        self._spend_action("move_both")
        deltas = {s: targets[s] - cur[s][:3] for s in targets}
        dmax = max(float(np.linalg.norm(d)) for d in deltas.values())
        clipped = dmax > MAX_TOTAL_M
        if clipped:
            k = MAX_TOTAL_M / dmax
            deltas = {s: d * k for s, d in deltas.items()}
        if MOTION_MODE == "path":
            out = self._path_move_both({s: cur[s][:3] + d for s, d in deltas.items()}, grips)
            final = {s: self._ee_pose(s) for s in _SIDES}
            off0 = cur["right"][:3] - cur["left"][:3]
            off1 = final["right"][:3] - final["left"][:3]
            reqs = {s: float(np.linalg.norm(d)) for s, d in deltas.items()}
            for s in out["per_arm"]:
                out["per_arm"][s]["requested_dist_m"] = round(reqs[s], 4)
            out.update(
                {
                    "requested_dist_m": round(max(reqs.values()), 4),
                    "final_dist_m": round(
                        max(v["final_dist_m"] for v in out["per_arm"].values()), 4
                    ),
                    "travelled_m": round(max(v["travelled_m"] for v in out["per_arm"].values()), 4),
                    "hand_offset_drift_m": round(float(np.linalg.norm(off1 - off0)), 4),
                    "clipped": bool(clipped),
                    "dxyz": {s: [round(float(v), 4) for v in d] for s, d in deltas.items()},
                }
            )
            if clipped:
                out["asked_dist_m"] = round(dmax, 4)
                out["clipped_to_m"] = round(MAX_TOTAL_M, 4)
            return out
        n = self._n_segments(min(dmax, MAX_TOTAL_M))
        steps, done = 0, 0
        travelled = dict.fromkeys(deltas, 0.0)
        out: dict[str, Any] = {}
        for i in range(1, n + 1):
            last = i == n
            wps = {s: cur[s][:3] + d * (i / n) for s, d in deltas.items()}
            out = self._servo_both(wps, grips, fine=last)
            steps += int(out["control_steps"])
            for s in travelled:
                travelled[s] += float(out["per_arm"][s]["travelled_m"])
            done = i
            if not out["ok"]:
                break
        final = {s: self._ee_pose(s) for s in _SIDES}
        for s, d in deltas.items():
            req = float(np.linalg.norm(d))
            out["per_arm"][s].update(
                {
                    "requested_dist_m": round(req, 4),
                    "final_dist_m": round(float(np.linalg.norm(cur[s][:3] + d - final[s][:3])), 4),
                    "travelled_m": round(travelled[s], 4),
                }
            )
        reqs = [float(np.linalg.norm(d)) for d in deltas.values()]
        off0 = cur["right"][:3] - cur["left"][:3]
        off1 = final["right"][:3] - final["left"][:3]
        out.update(
            {
                "requested_dist_m": round(max(reqs), 4),
                "final_dist_m": round(max(v["final_dist_m"] for v in out["per_arm"].values()), 4),
                "travelled_m": round(max(travelled.values()), 4),
                "control_steps": int(steps),
                "overshoot": bool(
                    out.get("overshoot")
                    or any(
                        r > 1e-4 and travelled[s] > OVERSHOOT_RATIO * r
                        for s, r in zip(deltas, reqs)
                    )
                ),
                "hand_offset_drift_m": round(float(np.linalg.norm(off1 - off0)), 4),
                "segments": int(n),
                "segments_done": int(done),
                "clipped": bool(clipped),
                "dxyz": {s: [round(float(v), 4) for v in d] for s, d in deltas.items()},
            }
        )
        if clipped:
            out["asked_dist_m"] = round(dmax, 4)
            out["clipped_to_m"] = round(MAX_TOTAL_M, 4)
        return out

    def lift_both(self, dz: float, gripper: Any = "hold") -> dict[str, Any]:
        """Both hands straight up (or down) by ``dz`` metres together -- the
        pot lifted by its two handles."""
        d = {"dxyz": [0.0, 0.0, float(dz)]}
        return self.move_both(left=d, right=dict(d), gripper_left=gripper, gripper_right=gripper)

    def rotate(self, drot: Any, gripper: Any = "hold", arm: str | None = None) -> dict[str, Any]:
        """Rotate the wrist by a WORLD-frame axis-angle delta, control point held."""
        self._require_cartesian()
        side = self._side(arm)
        rv = np.asarray(drot, dtype=np.float64).reshape(-1)
        if rv.shape[0] != 3:
            raise PrimitiveExecutionError("drot must be a 3-vector (axis-angle, radians)")
        angle = float(np.linalg.norm(rv))
        clipped = False
        if angle > MAX_STEP_RAD:
            rv = rv * (MAX_STEP_RAD / angle)
            clipped = True
        self._spend_action("rotate")
        cur = self._ee_pose(side)
        goal = _quat_mul(_rotvec_to_quat(rv), cur[3:])
        out = (
            self._path_move(side, cur[:3], goal, self._grip_for(side, gripper))
            if MOTION_MODE == "path"
            else self._servo_to(side, cur[:3], goal, self._grip_for(side, gripper))
        )
        out["clipped"] = clipped
        out["drot"] = [round(float(v), 4) for v in rv]
        return out

    def _drive_gripper(self, side: str, target: float) -> None:
        for _ in range(GRIPPER_STEPS):
            self._sim_action(self._hold_action({f"{side}_grip": target}))
            if self._episode_over():
                break

    def gripper(self, action: str = "close", arm: str | None = None) -> dict[str, Any]:
        """Open or close the fingers, arm held.  ``closed_empty`` = commanded
        shut and the MEASURED finger opening came back at the joint stop."""
        side = self._side(arm)
        target = self._grip_for(side, action)
        self._spend_action("gripper")
        self._drive_gripper(side, target)
        width = self._grip_norm(side)
        closing = target <= 0.5
        return {
            "ok": True,
            "arm": side,
            "action": str(action),
            "commanded": round(float(target), 3),
            "opening_norm": round(float(width), 3),
            "closed_empty": bool(closing and width <= GRIP_EMPTY_NORM),
        }

    def retreat(self, to: str = "takeover", arm: str | None = None) -> dict[str, Any]:
        """Put the hand back where it was when this intervention took over.
        Scene objects are not touched: this is not a rewind."""
        self._require_cartesian()
        side = self._side(arm)
        if to not in ("takeover", "pre_grasp"):
            raise PrimitiveExecutionError(f"retreat 'to' must be takeover or pre_grasp, got {to!r}")
        take = (self._takeover_pose or {}).get(side)
        if not take:
            raise PrimitiveExecutionError(
                "no takeover pose recorded for this intervention; retreat is unavailable"
            )
        self._spend_action("retreat")
        pose = np.asarray(take["pose"], dtype=np.float64)
        was_open = float(take["grip"]) > 0.5
        if was_open:
            # Retreating means giving back whatever the repair picked up.
            self._drive_gripper(side, 1.0)
        rot_before = round(
            float(np.degrees(_quat_geodesic_rad(pose[3:], self._ee_pose(side)[3:]))), 1
        )
        out = (
            self._path_move(side, pose[:3], pose[3:], float(take["grip"]))
            if MOTION_MODE == "path"
            else self._servo_to(
                side, pose[:3], pose[3:], float(take["grip"]), max_steps=MOVE_TO_MAX_STEPS * 2
            )
        )
        out.update(
            {
                "to": "takeover",
                "requested_to": str(to),
                "note": (
                    "pre_grasp is not recorded on RoboTwin; went to the takeover pose instead"
                    if to == "pre_grasp"
                    else None
                ),
                "fingers": "open" if was_open else "close",
                "rot_before_deg": rot_before,
                "rot_after_deg": out.get("rot_err_deg"),
            }
        )
        return out
