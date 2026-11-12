"""Native robodojo motion; runtime supplies execution budgets and method-policy hooks."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from openrsi.config.control.robodojo import (
    GRIP_EMPTY_NORM,
    GRIPPER_STEPS,
    MAX_STEP_M,
    MAX_STEP_RAD,
    MOVE_TO_MAX_STEPS,
    MOVE_TO_STEP_CLIP,
    MOVE_TO_TOL,
    OVERSHOOT_RATIO,
)
from openrsi.core.errors import PrimitiveExecutionError
from openrsi.utils.geometry import (
    _quat_geodesic_rad,
    _quat_mul,
    _quat_normalize,
    _rotvec_to_quat,
)


def _to_np(value: Any) -> Any:
    """torch tensor / warp array / sequence -> something numpy can take."""
    if hasattr(value, "detach"):
        return value.detach().cpu().numpy()
    if hasattr(value, "numpy"):
        return value.numpy()
    return value


def read_joint_limits(manager, robot, env_idx_list=None):
    """Read live articulation bounds in the same arm order as RobotManager.get_joint.

    RoboDojo publishes joint positions but no get_joint_limits method. The IK
    bridge must read IsaacLab's actual limits instead of assuming that method
    exists or replacing missing limits with invented wide bounds.
    """
    articulation = manager.robot_key[manager.robot_list.index(robot)]
    data = articulation.data
    limits = getattr(data, "joint_pos_limits", None)
    if limits is None:
        raise ValueError("RoboDojo articulation does not expose joint_pos_limits")
    array = np.asarray(_to_np(limits), dtype=np.float64)
    if array.ndim != 3 or array.shape[0] != manager.num_envs or array.shape[2] != 2:
        raise ValueError("Expected joint limits with shape [environments, joints, 2]")
    selected = list(range(manager.num_envs)) if env_idx_list is None else list(env_idx_list)
    if any(type(index) is not int or not 0 <= index < manager.num_envs for index in selected):
        raise ValueError("Invalid environment index for joint limits")
    output = dict.fromkeys(range(manager.num_envs))
    for index in selected:
        bounds = array[index, robot.arm_joint_indices].copy()
        if bounds.ndim != 2 or bounds.shape[1] != 2 or not np.isfinite(bounds).all():
            raise ValueError("Arm joint bounds must be finite pairs")
        if np.any(bounds[:, 0] > bounds[:, 1]):
            raise ValueError("Arm joint lower limit exceeds upper limit")
        output[index] = bounds
    return output


class RoboDojoControlMixin:
    """Physical controls composed by the runtime host with explicit policy hooks."""

    def _robot_for(self, side: str):
        """The ``target``-type robot whose arm name starts with ``side``."""
        env = self._require_env()
        for robot in env.robot_manager.robot_list:
            if getattr(robot, "type", None) != "target":
                continue
            if str(robot.arm_name).split("_")[0] == side:
                return robot
        raise PrimitiveExecutionError(
            f"no target arm named {side!r}; this robot exposes "
            f"{[r.arm_name for r in env.robot_manager.robot_list if getattr(r, 'type', None) == 'target']}"
        )

    def _active_arm(self) -> str:
        """Which hand is doing the work -- measured, not assumed.

        This is NOT a constant. Observed on the pod 2026-09-18: two episodes of
        the same task, ``general_pickup``, one worked by the right arm and the
        next by the left. A fixed default sends every repair to whichever hand
        happens to be idle, which does nothing and still spends the
        intervention -- and the judge, reading a telemetry line that says the
        left hand moved 27 cm, would be writing correct plans that drive the
        right one.

        Cumulative Cartesian travel over the recent chunks decides it. Before
        anything has moved there is no answer, so the configured default
        stands; ``RD_DEFAULT_ARM`` overrides for a deliberately one-armed run.
        """
        travel = {"left": 0.0, "right": 0.0}
        for entry in self._act_log[-12:]:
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
        if side not in ("left", "right"):
            raise PrimitiveExecutionError(f"arm must be 'left' or 'right', got {arm!r}")
        return side

    def _ee_pose(self, side: str, obs: Mapping[str, Any] | None = None) -> np.ndarray:
        """Current world ee pose of one arm: [x,y,z,qw,qx,qy,qz]."""
        state = (obs if obs is not None else self._observation()).get("state", {}) or {}
        pose = state.get(f"{side}_ee_pose")
        if pose is None:
            raise PrimitiveExecutionError(
                f"the env does not publish {side}_ee_pose; set `world_ee_state: true` in "
                "the env config, otherwise no Cartesian primitive can work"
            )
        arr = np.asarray(pose, dtype=np.float64).reshape(-1)
        if arr.shape[0] != 7:
            raise PrimitiveExecutionError(
                f"{side}_ee_pose has {arr.shape[0]} components, expected 7"
            )
        return arr

    def _grip_norm(self, side: str, obs: Mapping[str, Any] | None = None) -> float:
        state = (obs if obs is not None else self._observation()).get("state", {}) or {}
        val = state.get(f"{side}_ee_joint_state")
        if val is None:
            return 0.0
        return float(np.asarray(val, dtype=np.float64).reshape(-1)[0])

    def _joint_action(
        self,
        *,
        left_arm: Sequence[float],
        left_grip: float,
        right_arm: Sequence[float],
        right_grip: float,
    ) -> dict[str, np.ndarray]:
        """One joint-typed action dict, the shape ``validate_action_dict``
        expects for a two-arm robot (``eval_env.py:697-709``)."""
        return {
            "left_arm_joint_state": np.asarray(left_arm, dtype=np.float64).reshape(-1),
            "left_ee_joint_state": np.asarray(
                [float(np.clip(left_grip, 0.0, 1.0))], dtype=np.float64
            ),
            "right_arm_joint_state": np.asarray(right_arm, dtype=np.float64).reshape(-1),
            "right_ee_joint_state": np.asarray(
                [float(np.clip(right_grip, 0.0, 1.0))], dtype=np.float64
            ),
        }

    def _current_joint_action(self, obs: Mapping[str, Any] | None = None) -> dict[str, np.ndarray]:
        """A hold-everything action built from the measured joint state."""
        state = (obs if obs is not None else self._observation()).get("state", {}) or {}
        return self._joint_action(
            left_arm=np.asarray(state["left_arm_joint_state"], dtype=np.float64).reshape(-1),
            left_grip=self._grip_norm("left", obs),
            right_arm=np.asarray(state["right_arm_joint_state"], dtype=np.float64).reshape(-1),
            right_grip=self._grip_norm("right", obs),
        )

    def _solve_ik(self, side: str, target_pose: np.ndarray) -> np.ndarray | None:
        """cuRobo IK for one arm, world frame.  ``None`` = no solution.

        ``robot_manager.solve_ik`` seeds from the arm's current joints
        (``env/robot_manager/robot_manager.py:347``), so successive servo steps
        stay on the same IK branch instead of flipping elbow configuration
        between steps -- which is the whole reason the servo is incremental.
        """
        env = self._require_env()
        robot = self._robot_for(side)
        result = env.robot_manager.solve_ik(
            target_pose=[float(v) for v in np.asarray(target_pose).reshape(-1)],
            env_idx=0,
            robot=robot,
        )
        if not isinstance(result, Mapping) or result.get("status") != "Success":
            self._ik_failures += 1
            return None
        return np.asarray(result["joint_value"], dtype=np.float64).reshape(-1)

    def _servo_to(
        self,
        side: str,
        target_xyz: np.ndarray,
        target_quat: np.ndarray | None,
        grip: float,
        *,
        max_steps: int = MOVE_TO_MAX_STEPS,
        tol: float = MOVE_TO_TOL,
    ) -> dict[str, Any]:
        """Incremental IK servo toward a world pose.  The workhorse.

        One ``take_action`` per iteration, each asking for at most
        ``MOVE_TO_STEP_CLIP`` of travel, re-reading the measured pose in
        between.  Stops on arrival, on the iteration cap, when IK fails, or
        when the measured pose stops converging -- the last being the only
        honest detector for "the arm is fighting a contact", since there is no
        force sensor on this robot.
        """
        obs = self._observation()
        start = self._ee_pose(side, obs)
        requested = float(np.linalg.norm(np.asarray(target_xyz, dtype=np.float64) - start[:3]))
        goal_quat = (
            _quat_normalize(target_quat) if target_quat is not None else _quat_normalize(start[3:])
        )

        travelled = 0.0
        last_dist = requested
        stalled = 0
        reason = "arrived"
        steps = 0
        for _ in range(int(max_steps)):
            obs = self._observation()
            cur = self._ee_pose(side, obs)
            delta = np.asarray(target_xyz, dtype=np.float64) - cur[:3]
            dist = float(np.linalg.norm(delta))
            rot_err = _quat_geodesic_rad(goal_quat, cur[3:])
            # ``steps > 0``: always take at least one control step, even when
            # the hand is already within tolerance -- the gripper command
            # rides on the same action, and a nudge smaller than the tolerance
            # that also asks for a close must still close.
            if dist <= tol and rot_err <= 0.08 and steps > 0:
                reason = "arrived"
                break
            step = delta if dist <= MOVE_TO_STEP_CLIP else delta * (MOVE_TO_STEP_CLIP / dist)
            waypoint = np.concatenate([cur[:3] + step, goal_quat])
            joints = self._solve_ik(side, waypoint)
            if joints is None:
                reason = "ik_failed"
                break
            other = "left" if side == "right" else "right"
            state = obs.get("state", {}) or {}
            arms = {
                side: joints,
                other: np.asarray(state[f"{other}_arm_joint_state"], dtype=np.float64).reshape(-1),
            }
            grips = {side: grip, other: self._grip_norm(other, obs)}
            self._sim_action(
                self._joint_action(
                    left_arm=arms["left"],
                    left_grip=grips["left"],
                    right_arm=arms["right"],
                    right_grip=grips["right"],
                )
            )
            steps += 1
            after = self._ee_pose(side)
            travelled += float(np.linalg.norm(after[:3] - cur[:3]))
            new_dist = float(np.linalg.norm(np.asarray(target_xyz, dtype=np.float64) - after[:3]))
            if new_dist > last_dist - 1e-4:
                stalled += 1
                if stalled >= 3:
                    reason = "stalled"
                    break
            else:
                stalled = 0
            last_dist = new_dist
            if bool(self._require_env().end_flag[0]):
                reason = "episode_end"
                break
        else:
            reason = "step_cap"

        final = self._ee_pose(side)
        final_dist = float(np.linalg.norm(np.asarray(target_xyz, dtype=np.float64) - final[:3]))
        ok = final_dist <= tol and reason in ("arrived",)
        overshot = requested > 1e-4 and travelled > OVERSHOOT_RATIO * requested
        out = {
            "ok": bool(ok),
            "arm": side,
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
        if not ok:
            # One failed Cartesian command means the arm is somewhere the IK
            # cannot work from; the remaining Cartesian ops would fail the
            # same way, and letting the model retry them just burns budget.
            self._cartesian_blocked = True
            self._window_faults += 1
        return out

    def _grip_for(self, side: str, gripper: Any, obs: Mapping[str, Any] | None = None) -> float:
        """Resolve a plan's ``gripper`` field to a normalised command.

        ``"hold"`` means "whatever the fingers are doing now", which on this
        robot is the measured normalised opening -- not a separate -1/+1
        channel as on RoboCasa's OSC action.
        """
        if gripper is None or gripper == "hold":
            return self._grip_norm(side, obs)
        if isinstance(gripper, str):
            key = gripper.lower()
            if key in ("open", "release"):
                return 1.0
            if key in ("close", "grasp", "shut"):
                return 0.0
            raise PrimitiveExecutionError(f"gripper must be hold/open/close, got {gripper!r}")
        # A NUMBER is always RoboCasa's OSC gripper convention: -1 opens,
        # +1 closes, 0 holds.  That is what ``cli/rex.py`` sends
        # (rex.py:230,255,259,263) and what the judge prompts teach, so plans
        # written for RoboCasa carry it too.  RoboDojo's own channel is a
        # normalised opening where 1.0 is OPEN -- the opposite at both ends --
        # so a number is interpreted, never clamped: clamping +1 would leave
        # the fingers open when the model asked for a grasp.
        value = float(gripper)
        if value < 0.0:
            return 1.0
        if value > 0.0:
            return 0.0
        return self._grip_norm(side, obs)

    def move_to(
        self, xyz: Any, gripper: Any = "hold", arm: str | None = None, quat: Any = None
    ) -> dict[str, Any]:
        """Servo the end-effector to a world position, wrist held or as given."""
        self._require_cartesian()
        side = self._side(arm)
        self._spend_action("move_to")
        target = np.asarray(xyz, dtype=np.float64).reshape(-1)
        if target.shape[0] != 3:
            raise PrimitiveExecutionError("xyz must be 3 numbers (world metres)")
        cur = self._ee_pose(side)
        dist = float(np.linalg.norm(target - cur[:3]))
        clipped = False
        if dist > MAX_STEP_M and not self._is_visited(side, target):
            target = cur[:3] + (target - cur[:3]) * (MAX_STEP_M / dist)
            clipped = True
        out = self._servo_to(
            side,
            target,
            _quat_normalize(np.asarray(quat, dtype=np.float64)) if quat is not None else None,
            self._grip_for(side, gripper),
        )
        out["clipped"] = clipped
        return out

    def nudge(
        self,
        dxyz: Any,
        gripper: Any = "hold",
        arm: str | None = None,
        max_norm: float | None = MAX_STEP_M,
    ) -> dict[str, Any]:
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
        out = self._servo_to(side, cur[:3] + delta, None, self._grip_for(side, gripper))
        out["clipped"] = clipped
        out["dxyz"] = [round(float(v), 4) for v in delta]
        return out

    def lift(self, dz: float, gripper: Any = "hold", arm: str | None = None) -> dict[str, Any]:
        return self.nudge([0.0, 0.0, float(dz)], gripper=gripper, arm=arm)

    def rotate(self, drot: Any, gripper: Any = "hold", arm: str | None = None) -> dict[str, Any]:
        """Rotate the wrist by an axis-angle delta, position held."""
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
        out = self._servo_to(side, cur[:3], goal, self._grip_for(side, gripper))
        out["clipped"] = clipped
        out["drot"] = [round(float(v), 4) for v in rv]
        return out

    def gripper(self, action: str = "close", arm: str | None = None) -> dict[str, Any]:
        """Open or close the fingers, arm held where it is.

        ``closed_empty`` is inferred from the measured opening after the
        command settles: this robot has no force sensor and no finger-gap in
        metres, so "commanded shut and the fingers met" is the only available
        empty-closure test.
        """
        side = self._side(arm)
        target = self._grip_for(side, action)
        self._spend_action("gripper")
        obs = self._observation()
        state = obs.get("state", {}) or {}
        left = np.asarray(state["left_arm_joint_state"], dtype=np.float64).reshape(-1)
        right = np.asarray(state["right_arm_joint_state"], dtype=np.float64).reshape(-1)
        grips = {"left": self._grip_norm("left", obs), "right": self._grip_norm("right", obs)}
        grips[side] = target
        for _ in range(GRIPPER_STEPS):
            self._sim_action(
                self._joint_action(
                    left_arm=left,
                    left_grip=grips["left"],
                    right_arm=right,
                    right_grip=grips["right"],
                )
            )
            if bool(self._require_env().end_flag[0]):
                break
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

        The takeover point was reached by the policy under its own power, so
        it is a point the arm demonstrably can occupy -- which is what makes
        this the one recovery move worth having when a repair leaves the hand
        somewhere unworkable.  Scene objects are not touched: this is not a
        rewind.
        """
        self._require_cartesian()
        side = self._side(arm)
        if to not in ("takeover", "pre_grasp"):
            raise PrimitiveExecutionError(f"retreat 'to' must be takeover or pre_grasp, got {to!r}")
        # RoboCasa's ``pre_grasp`` is "the approach point just before the last
        # empty closure", reconstructed from its finger-width history. This
        # robot reports a normalised opening, not a width, and the state
        # machine that records that point does not exist here yet -- so the
        # request is honoured with the nearest thing we do have, and the reply
        # says so rather than pretending.
        take = (self._takeover_pose or {}).get(side)
        if not take:
            raise PrimitiveExecutionError(
                "no takeover pose recorded for this intervention; retreat is unavailable"
            )
        self._spend_action("retreat")
        pose = np.asarray(take["pose"], dtype=np.float64)
        was_open = float(take["grip"]) > GRIP_EMPTY_NORM
        if was_open:
            # Retreating means giving back whatever the repair picked up.
            obs = self._observation()
            state = obs.get("state", {}) or {}
            grips = {"left": self._grip_norm("left", obs), "right": self._grip_norm("right", obs)}
            grips[side] = 1.0
            for _ in range(GRIPPER_STEPS):
                self._sim_action(
                    self._joint_action(
                        left_arm=np.asarray(
                            state["left_arm_joint_state"], dtype=np.float64
                        ).reshape(-1),
                        left_grip=grips["left"],
                        right_arm=np.asarray(
                            state["right_arm_joint_state"], dtype=np.float64
                        ).reshape(-1),
                        right_grip=grips["right"],
                    )
                )
        rot_before = round(
            float(np.degrees(_quat_geodesic_rad(pose[3:], self._ee_pose(side)[3:]))), 1
        )
        out = self._servo_to(
            side,
            pose[:3],
            pose[3:],
            float(take["grip"]),
            max_steps=MOVE_TO_MAX_STEPS * 2,
        )
        out.update(
            {
                "to": "takeover",
                "requested_to": str(to),
                "note": (
                    "pre_grasp is not recorded on RoboDojo; went to the takeover pose instead"
                    if to == "pre_grasp"
                    else None
                ),
                "fingers": "open" if was_open else "close",
                "rot_before_deg": rot_before,
                "rot_after_deg": out.get("rot_err_deg"),
            }
        )
        return out
