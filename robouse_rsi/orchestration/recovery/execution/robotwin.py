"""RoboTwin execution profile: budgets, policy delegation, plan execution and recovery."""

from __future__ import annotations

import os
import time
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from robouse_rsi.config.control.robotwin import (
    _SIDES,
    CONTROL_POINT,
    INTERVENE_CHARGES_STEP_LIM,
    MAX_RESETS,
)
from robouse_rsi.core.errors import PrimitiveExecutionError
from robouse_rsi.integrations.benchmarks.control.robotwin import RoboTwinControlMixin
from robouse_rsi.integrations.benchmarks.observations.robotwin_control import (
    RoboTwinObservationMixin,
)
from robouse_rsi.integrations.benchmarks.state.robotwin import RoboTwinStateMixin
from robouse_rsi.orchestration.recovery.planning.robotwin_rules import RoboTwinPlanRules


class RoboTwinExecutionMixin(
    RoboTwinPlanRules, RoboTwinStateMixin, RoboTwinObservationMixin, RoboTwinControlMixin
):
    _PLAN_OPS = {
        "move_to",
        "nudge",
        "lift",
        "rotate",
        "gripper",
        "retreat",
        "policy",
        "move_both",
        "lift_both",
        "locate",
    }

    _CARTESIAN_OPS = ("move_to", "nudge", "lift", "rotate", "retreat", "move_both", "lift_both")

    _BIMANUAL_OPS = ("move_both", "lift_both")

    _PLAN_POLICY_MAX_CHUNKS = int(os.environ.get("PLAN_POLICY_MAX_CHUNKS", "2"))

    _PLAN_POLICY_MAX_TOTAL = int(os.environ.get("PLAN_POLICY_MAX_TOTAL", "4"))

    _PRIVILEGED_METHODS = frozenset(
        {
            "harness_read_state_privileged",
            "harness_env_meta",
            "harness_advance",
            "harness_episode_begin",
            "harness_release_env",
            "harness_quit",
            "harness_open_action_budget",
            "harness_judge_lock",
            "harness_round_begin",
            "harness_round_status",
            "restore_snapshot",
            "make_failure",
            "reset_to_failure",
            "run_episode_to_failure",
            "resume_episode",
            "debug_reset",
            "unproject_batch",
            "reset_step_counter",
            "harness_oracle_grasp",
            "harness_checkpoint",
            "harness_state_digest",
        }
    )

    ACT_LOG_POSE_POINT = "ee"

    def _init_intervention_state(self) -> None:
        """Called from the host's ``__init__`` (and at episode begin)."""
        from robouse_rsi.config.intervention import PlanRules

        if not hasattr(self, "plan_rules"):
            self.plan_rules = PlanRules.from_environment(os.environ)
        self._round_budget: int | None = None
        self._round_used: int = 0
        self._round_index: int = 0
        self._round_token: str | None = None
        self._round_policy_chunks: int = 0
        # Hand-backs already tried in THIS intervention window, across rewinds. reset_window zeroes
        # _round_policy_chunks (the chunk cap), which also erased the evidence R2 needs: after a
        # rewind a manual close was refused again even though 3 hand-backs had failed (rtj12b
        # pick_dual_bottles: 6 identical "reopen + hand back" attempts, close never allowed).
        self._window_handbacks: int = 0
        # A non-policy step has run since the last hand-back (R1 is about "earn each hand-back").
        self._repaired_since_handback: bool = False
        # No-repeat gate: plans that ran in the current attempt, and those of attempts already
        # rewound (failed) in this window. A rewound attempt must not be replayed verbatim.
        self._attempt_plan_sigs: list[tuple] = []
        self._failed_plan_sigs: list[tuple[int, tuple]] = []
        self._attempt_no: int = 1
        self._allow_cosmos: bool = True
        self._judge_locked: bool = False
        self._judge_token: str | None = None
        self._resets_used: int = 0
        self._resets_this_window: int = 0
        self._window_snapshot: dict[str, Any] | None = None
        self._checkpoint: dict[str, Any] | None = None
        self._takeover_pose: dict[str, Any] | None = None
        self._window_faults: int = 0
        self._cartesian_blocked: bool = False
        self._intervene_steps: int = 0
        self._default_arm: str = os.environ.get("RT_DEFAULT_ARM", "right")
        self._ik_failures: int = 0

    def _intervention_rpc(self) -> dict[str, Any]:
        return {
            "harness_open_action_budget": self.harness_open_action_budget,
            "harness_close_action_budget": self.harness_close_action_budget,
            "harness_judge_lock": self.harness_judge_lock,
            "harness_judge_unlock": self.harness_judge_unlock,
            "harness_round_begin": self.harness_round_begin,
            "harness_round_status": self.harness_round_status,
            "reset_window": self.reset_window,
            "execute_plan": self.execute_plan,
            "move_to": self.move_to,
            "nudge": self.nudge,
            "lift": self.lift,
            "rotate": self.rotate,
            "gripper": self.gripper,
            "retreat": self.retreat,
            "move_both": self.move_both,
            "lift_both": self.lift_both,
            "read_state": self.read_state,
            "render": self.render,
            "unproject": self.unproject,
            "restore_snapshot": self.restore_snapshot,
            "harness_checkpoint": self.harness_checkpoint,
            "harness_state_digest": self.harness_state_digest,
        }

    def _sim_action(self, action: Sequence[float]) -> None:
        """Apply one 14-dim qpos control step that does NOT spend the policy's
        budget: ``take_action`` increments ``take_action_cnt`` and no-ops at
        ``take_action_cnt == step_lim``; lift the limit for the call, restore
        the counter afterwards, keep our own tally.  The task's own success
        latch (``eval_success``) is left alone."""
        env = self._require_env()
        before = int(env.take_action_cnt)
        saved_lim = env.step_lim
        if not INTERVENE_CHARGES_STEP_LIM and saved_lim is not None:
            env.step_lim = int(saved_lim) + 1_000_000
        try:
            env.take_action(np.asarray(action, dtype=np.float64).reshape(-1), action_type="qpos")
        finally:
            env.step_lim = saved_lim
            if not INTERVENE_CHARGES_STEP_LIM:
                env.take_action_cnt = before
        self._intervene_steps += 1

    def _spend_action(self, name: str) -> None:
        if self._round_budget is None:
            return
        if self._round_used >= self._round_budget:
            raise PrimitiveExecutionError(
                f"round action budget exhausted ({self._round_used}/{self._round_budget}): "
                "this round is over. Stop calling actions and write your summary.",
                reason="budget",
            )
        self._round_used += 1

    def harness_open_action_budget(
        self,
        budget: int,
        allow_cosmos: bool = True,
        round_index: int | None = None,
        control_token: str | None = None,
    ) -> dict[str, Any]:
        """HARNESS ONLY: open one intervention window.  Does not rewind."""
        self._round_budget = int(budget)
        self._round_used = 0
        self._round_policy_chunks = 0
        self._window_handbacks = 0
        self._repaired_since_handback = False
        self._attempt_plan_sigs = []
        self._failed_plan_sigs = []
        self._attempt_no = 1
        self._round_token = str(control_token) if control_token else None
        self._allow_cosmos = bool(allow_cosmos)
        self._round_index = int(round_index) if round_index is not None else self._round_index + 1
        self._resets_this_window = 0
        self._window_faults = 0
        self._cartesian_blocked = False
        try:
            self._window_snapshot = self._capture_snapshot("window_open")
        except Exception as exc:
            self._window_snapshot = None
            self._log({"ts": time.time(), "method": "snapshot_failed", "error": repr(exc)})
        self._takeover_pose = self._capture_takeover_pose()
        snap = self._window_snapshot or {}
        return {
            "ok": True,
            "round_index": self._round_index,
            "round_budget": self._round_budget,
            "round_used": self._round_used,
            "allow_cosmos": self._allow_cosmos,
            "step_count": int(getattr(self, "_step_count", 0)),
            "token_required": self._round_token is not None,
            "reset_available": self._window_snapshot is not None,
            "resets_left": int(MAX_RESETS - self._resets_used),
            "objects_snapshotted": len((snap.get("entities") or {}).get("actors") or {})
            + len((snap.get("entities") or {}).get("articulations") or {}),
            # RoboTwin has no cloth/fluid: every task is rigid + articulated.
            "objects_not_snapshottable": [],
        }

    def harness_close_action_budget(self, control_token: str | None = None) -> dict[str, Any]:
        if self._round_token and str(control_token or "") != self._round_token:
            raise PermissionError(
                "closing the action budget requires the harness control token issued "
                "when the window was opened; this is a harness-only operation."
            )
        used = self._round_used
        resets = self._resets_this_window
        self._round_token = None
        self._round_budget = 0
        self._allow_cosmos = True
        self._resets_this_window = 0
        self._window_snapshot = None
        self._cartesian_blocked = False
        return {
            "ok": True,
            "actions_used": int(used),
            "resets": int(resets),
            "resets_used_total": int(self._resets_used),
            "intervene_control_steps": int(self._intervene_steps),
            "ik_failures": int(self._ik_failures),
        }

    def harness_judge_lock(self, control_token: str | None = None) -> dict[str, Any]:
        self._judge_locked = True
        self._judge_token = str(control_token) if control_token else None
        return {"ok": True, "judge_locked": True, "token_required": self._judge_token is not None}

    def harness_judge_unlock(self, control_token: str | None = None) -> dict[str, Any]:
        if self._judge_token and str(control_token or "") != self._judge_token:
            raise PermissionError(
                "unlocking the judge turn requires the harness control token issued "
                "when it was locked; this is a harness-only operation."
            )
        self._judge_locked = False
        self._judge_token = None
        return {"ok": True, "judge_locked": False}

    def harness_round_begin(self, budget: int, round_index: int | None = None) -> dict[str, Any]:
        """HARNESS ONLY: rewind to the last ``harness_checkpoint`` (if any) and
        open a fresh action budget -- RoboCasa's round semantics, with the
        checkpoint standing in for RoboCasa's failure snapshot."""
        rewound = False
        if self._checkpoint:
            self._apply_snapshot(self._checkpoint)
            rewound = True
        out = self.harness_open_action_budget(budget=budget, round_index=round_index)
        out["rewound_to_checkpoint"] = rewound
        out.update(self.harness_round_status())
        return out

    def harness_round_status(self) -> dict[str, Any]:
        status: dict[str, Any] = {
            "round_index": self._round_index,
            "round_budget": self._round_budget,
            "round_used": self._round_used,
            "allow_cosmos": self._allow_cosmos,
            "step_count": int(getattr(self, "_step_count", 0)),
            "intervene_control_steps": int(self._intervene_steps),
        }
        if getattr(self, "_env", None) is not None:
            status["oracle"] = self._oracle()
        return status

    def harness_checkpoint(self, tag: str = "manual") -> dict[str, Any]:
        """HARNESS ONLY: take a snapshot without opening a window.

        Stored both as the window snapshot (so ``restore-window`` restores it,
        as on RoboDojo) and as the round checkpoint ``harness_round_begin``
        rewinds to."""
        snap = self._capture_snapshot(str(tag))
        self._window_snapshot = snap
        self._checkpoint = snap
        return {"ok": True, "tag": str(tag), "step_count": int(getattr(self, "_step_count", 0))}

    def harness_state_digest(self) -> dict[str, Any]:
        """HARNESS ONLY: a comparable fingerprint of the whole simulated world.

        Same shape as the RoboDojo digest (``scene`` = {key: {sum, absmax,
        shape}}), plus ``values`` per key so a fidelity test can report the
        worst per-component delta instead of just "differs"."""
        env = self._require_env()
        digest: dict[str, Any] = {}
        ents = self._capture_entities()
        for kind in ("actors", "articulations"):
            for name, fields in ents[kind].items():
                for field, value in fields.items():
                    if isinstance(value, bool):
                        continue
                    arr = np.asarray(value, dtype=np.float64)
                    digest[f"{kind}/{name}/{field}"] = {
                        "sum": round(float(np.nansum(arr)), 6),
                        "absmax": round(float(np.nanmax(np.abs(arr))) if arr.size else 0.0, 6),
                        "shape": list(arr.shape),
                        "values": [round(float(v), 7) for v in arr.reshape(-1)],
                    }
        try:
            success_now = bool(env.check_success())
        except Exception as exc:
            success_now = f"error: {type(exc).__name__}: {exc}"
        return {
            "scene": digest,
            "unsnapshottable": [],
            "left_ee_pose": [round(float(v), 6) for v in self._ee_pose("left")],
            "right_ee_pose": [round(float(v), 6) for v in self._ee_pose("right")],
            "control_point": CONTROL_POINT,
            "opening": {s: round(self._grip_norm(s), 6) for s in _SIDES},
            "gripper_cmd": {s: round(self._grip_cmd(s), 6) for s in _SIDES},
            "take_action_cnt": int(env.take_action_cnt),
            "end_flag": bool(self._episode_over()),
            "success": bool(getattr(env, "eval_success", False)),
            "check_success": success_now,
            "step_count": int(getattr(self, "_step_count", 0)),
            "committed_timestep": int(
                (getattr(self, "_episode", None) or {}).get("committed_timestep") or 0
            ),
            "oracle": self._oracle(),
        }

    def restore_snapshot(self, which: str = "window", **_ignored: Any) -> dict[str, Any]:
        """HARNESS ONLY: put the world back to the stored snapshot.

        ``cli/tools_commands.py restore-snapshot`` also sends ``anchor_id`` /
        ``anchors_jsonl`` (RoboCasa's cross-process anchors); those are not
        supported here and are refused explicitly rather than misread."""
        if _ignored.get("anchor_id") is not None:
            return {"ok": False, "error": "cross-process anchors are not supported on RoboTwin"}
        if which != "window" or not self._window_snapshot:
            return {"ok": False, "error": "no snapshot stored"}
        self._apply_snapshot(self._window_snapshot)
        return {
            "ok": True,
            "step_count": int(getattr(self, "_step_count", 0)),
            "tag": self._window_snapshot.get("tag"),
        }

    def reset_window(self) -> dict[str, Any]:
        """Rewind to the start of THIS intervention and refill the budget."""
        self._require_env()
        if self._round_budget is None or self._round_budget <= 0:
            return {"ok": False, "error": "not inside an intervention window; nothing to rewind"}
        if self._resets_used >= MAX_RESETS:
            return {
                "ok": False,
                "error": f"no resets left this episode (used {MAX_RESETS})",
                "resets_used": int(self._resets_used),
            }
        if not self._window_snapshot:
            return {
                "ok": False,
                "error": "the snapshot for this window was not captured; cannot rewind",
            }
        self._apply_snapshot(self._window_snapshot)
        # The window's chunks never happened: drop their _act_log entries too,
        # or the active-arm vote would still count them.
        n = self._window_snapshot.get("act_log_len")
        log = getattr(self, "_act_log", None)
        if isinstance(n, int) and isinstance(log, list) and len(log) > n:
            del log[n:]
        self._resets_used += 1
        self._resets_this_window += 1
        self._round_used = 0
        self._round_policy_chunks = 0
        self._repaired_since_handback = (
            False  # the scene is back; _window_handbacks is kept on purpose
        )
        self._failed_plan_sigs.extend((self._attempt_no, sig) for sig in self._attempt_plan_sigs)
        self._attempt_plan_sigs = []
        self._attempt_no += 1
        self._window_faults = 0
        self._cartesian_blocked = False
        return {
            "ok": True,
            "note": "rewound to the start of this intervention; action budget refilled",
            "actions_budget": int(self._round_budget),
            "actions_used": 0,
            "resets_used": int(self._resets_used),
            "resets_left": int(MAX_RESETS - self._resets_used),
        }

    def _capture_takeover_pose(self) -> dict[str, Any] | None:
        try:
            out: dict[str, Any] = {
                side: {
                    "pose": [float(v) for v in self._ee_pose(side)],
                    "grip": float(self._grip_cmd(side)),
                }
                for side in _SIDES
            }
            out["step_count"] = int(getattr(self, "_step_count", 0))
            return out
        except Exception:
            return None

    def _resolve_plan_target(self, target: Any) -> tuple[list[float], dict[str, Any]]:
        """A plan's ``target`` -> world xyz.  Accepts ``{"xyz": [...]}``,
        a bare ``[x, y, z]`` and ``{"pixel": [row, col], "camera": ..., "dz": ...}``."""
        if isinstance(target, (list, tuple)):
            xyz = [float(v) for v in target]
            if len(xyz) != 3:
                raise PrimitiveExecutionError("a bare target must be 3 numbers [x, y, z]")
            return xyz, {"from": "xyz"}
        if not isinstance(target, Mapping):
            raise PrimitiveExecutionError("target must be an object with 'xyz' or 'pixel'")
        if "xyz" in target:
            xyz = [float(v) for v in target["xyz"]]
            if len(xyz) != 3:
                raise PrimitiveExecutionError("target.xyz must have 3 numbers")
            return xyz, {"from": "xyz"}
        if "bbox" in target:
            q = self.locate_region(target["bbox"], camera=str(target.get("camera") or "primary"))
            xyz = list(q["median_xyz"])
            dz = float(target.get("dz") or 0.0)
            xyz[2] += dz
            return xyz, {"from": "bbox", **q, "dz": dz}
        if "pixel" not in target:
            raise PrimitiveExecutionError("target needs 'xyz', 'pixel' or 'bbox'")
        try:
            row, col = (int(v) for v in target["pixel"])
        except Exception as exc:
            raise PrimitiveExecutionError("target.pixel must be [row, col]") from exc
        camera = str(target.get("camera") or "primary")
        # The judge reads pixels off the FRAME_SIZE x FRAME_SIZE copies it is shown (256 x 256),
        # unproject needs the camera's native grid (D435: 320 x 240): rescale each axis.
        frame = self._frame_size()
        nrow, ncol = row, col
        if frame:
            try:
                _, cam = self._camera_object(camera)
                nh, nw = int(cam.get_height()), int(cam.get_width())
                nrow = int(round((row + 0.5) * nh / float(frame) - 0.5))
                ncol = int(round((col + 0.5) * nw / float(frame) - 0.5))
            except PrimitiveExecutionError:
                raise
            except Exception:
                pass
        hit = self.unproject(row=nrow, col=ncol, camera=camera)
        xyz = [float(v) for v in hit["world_xyz"]]
        dz = float(target.get("dz") or 0.0)
        xyz[2] += dz
        return xyz, {
            "from": "pixel",
            "pixel": [row, col],
            "native_pixel": [nrow, ncol],
            "camera": camera,
            "surface_xyz": hit["world_xyz"],
            "dz": dz,
        }

    def _plan_reply(
        self,
        *,
        ok: bool,
        log: list,
        stop_reason: str,
        stopped_at: Any,
        remaining: list,
        frames: bool,
        rewritten: Sequence[str] = (),
    ) -> dict[str, Any]:
        state = self._proprio_state()
        state.pop("recent_chunks", None)
        return {
            "ok": bool(ok),
            # what _plan_fix changed before running the plan, so the judge sees it in the report
            **({"rewritten": list(rewritten)} if rewritten else {}),
            "executed": log,
            "stop_reason": stop_reason,
            "stopped_at": stopped_at,
            "remaining": remaining,
            "remaining_count": len(remaining),
            "actions_used": int(self._round_used),
            "actions_budget": (int(self._round_budget) if self._round_budget is not None else None),
            "resets_left": int(MAX_RESETS - self._resets_used),
            "cartesian_blocked": bool(self._cartesian_blocked),
            "state": state,
            "frames": self.render()["rgb"] if frames else {},
        }

    def execute_plan(self, plan: Any, max_steps: int = 8) -> dict[str, Any]:
        from copy import deepcopy

        revision = {"original": deepcopy(plan), "revised": None, "reasons": []}
        result = self._execute_plan(plan, max_steps, revision=revision)
        return {**result, "plan_revision": revision}

    def _execute_plan(self, plan: Any, max_steps: int, *, revision) -> dict[str, Any]:
        """Run a plan step by step, stopping at the first abort condition.

        Stop reasons: ``plan_complete``, ``budget``, ``closed_empty``,
        ``servo_missed``, ``move_clipped``, ``overshoot``, ``policy_cap``,
        ``episode_end``, ``error``.  No ``contact`` (no wrist F/T sensor).

        Ops: move_to, nudge, lift, rotate, gripper, retreat, policy (one arm,
        ``"arm"``), and the two-hand ops
        ``{"op": "move_both", "left": {"xyz"|"dxyz": [..]}, "right": {...},
        "gripper_left": ..., "gripper_right": ...}`` and
        ``{"op": "lift_both", "dz": 0.05, "gripper": "hold"}``.
        """
        self._require_env()
        if not isinstance(plan, (list, tuple)) or not plan:
            raise ValueError("plan must be a non-empty list of steps")
        if len(plan) > int(max_steps):
            raise ValueError(f"plan has {len(plan)} steps; at most {int(max_steps)} are allowed")

        plan, fix_notes = self._plan_fix(plan)
        from copy import deepcopy

        revision.update(revised=deepcopy(plan), reasons=list(fix_notes))
        bad = self._plan_gate(plan)
        if bad is not None:
            index, why = bad
            op = str(plan[index].get("op")) if isinstance(plan[index], dict) else "?"
            return self._plan_reply(
                ok=False,
                log=[{"step": index, "op": op, "error": why}],
                stop_reason="error",
                stopped_at=-1,
                remaining=list(plan),
                frames=False,
            )
        if any(isinstance(st, dict) and str(st.get("op")) != "policy" for st in plan):
            self._attempt_plan_sigs.append(
                self._plan_sig([st if isinstance(st, dict) else {} for st in plan])
            )

        log: list[dict[str, Any]] = []
        stop_reason = "plan_complete"
        stopped_at: int | None = None
        for i, raw in enumerate(plan):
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
            if self._episode_over():
                # Success latched or the policy's step limit is spent: nothing
                # may run after the episode has ended.
                stop_reason, stopped_at = "episode_end", (i - 1 if i else -1)
                if i == 0:
                    log.append({"step": 0, "op": op, "error": "the episode has already ended"})
                break
            arm = raw.get("arm")
            entry: dict[str, Any] = {"step": i, "op": op}
            try:
                entry["arm"] = "both" if op in self._BIMANUAL_OPS else self._side(arm)
                grip = raw.get("gripper", "hold")
                if op == "move_both":
                    res = self.move_both(
                        left=raw.get("left"),
                        right=raw.get("right"),
                        gripper_left=raw.get("gripper_left", grip),
                        gripper_right=raw.get("gripper_right", grip),
                    )
                elif op == "lift_both":
                    if "dz" not in raw:
                        raise PrimitiveExecutionError(
                            'lift_both needs "dz" (metres, + is up)', reason="error"
                        )
                    entry["dz"] = round(float(raw["dz"]), 4)
                    res = self.lift_both(dz=float(raw["dz"]), gripper=grip)
                elif op == "move_to":
                    xyz, how = self._resolve_plan_target(raw.get("target"))
                    entry["target"] = [round(v, 4) for v in xyz]
                    entry["target_from"] = how
                    res = self.move_to(xyz=xyz, gripper=grip, arm=arm, quat=raw.get("quat"))
                elif op == "nudge":
                    res = self.nudge(dxyz=raw["dxyz"], gripper=grip, arm=arm)
                elif op == "lift":
                    res = self.lift(dz=float(raw["dz"]), gripper=grip, arm=arm)
                    entry["dz"] = round(float(raw["dz"]), 4)
                elif op == "rotate":
                    res = self.rotate(drot=raw["drot"], gripper=grip, arm=arm)
                elif op == "retreat":
                    res = self.retreat(to=str(raw.get("to") or "takeover"), arm=arm)
                elif op == "gripper":
                    res = self.gripper(
                        action=str(raw.get("state") or raw.get("action") or "close"), arm=arm
                    )
                elif op == "locate":
                    # perception only: no motion, no action budget, no sim step
                    if "bbox" in raw:
                        res = self.locate_region(
                            raw["bbox"], camera=str(raw.get("camera") or "primary")
                        )
                    else:
                        row, col = (int(v) for v in raw["pixel"])
                        xyz, how = self._resolve_plan_target(
                            {"pixel": [row, col], "camera": raw.get("camera") or "primary"}
                        )
                        res = {"median_xyz": [round(v, 4) for v in xyz], **how}
                    res["ok"] = True
                else:
                    res, done = self._plan_policy_step(raw, entry)
                    if done is not None:
                        stop_reason, stopped_at = done, i
                        log.append(entry)
                        break
            except PrimitiveExecutionError as exc:
                entry["error"] = str(exc)
                log.append(entry)
                stopped_at, stop_reason = i, exc.reason
                break
            except Exception as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
                log.append(entry)
                stopped_at, stop_reason = i, "error"
                break

            entry.update({k: v for k, v in res.items() if k != "ok"})
            entry["ok"] = bool(res.get("ok", True))
            log.append(entry)
            if op != "policy":
                self._repaired_since_handback = True

            if res.get("closed_empty"):
                stop_reason, stopped_at = "closed_empty", i
                break
            if res.get("servo_stop") == "episode_end":
                stop_reason, stopped_at = "episode_end", i
                break
            if res.get("overshoot"):
                stop_reason, stopped_at = "overshoot", i
                break
            if op in self._CARTESIAN_OPS and not res.get("ok", True):
                stop_reason, stopped_at = (
                    (
                        "move_clipped"
                        if res.get("clipped")
                        else "move_residual"
                        if res.get("motion") == "path"
                        else "servo_missed"
                    ),
                    i,
                )
                break
            if self._episode_over():
                stop_reason, stopped_at = "episode_end", i
                break
            if self._round_budget is not None and self._round_used >= self._round_budget:
                stop_reason, stopped_at = "budget", i
                break

        remaining = [] if stopped_at is None else list(plan[max(stopped_at, -1) + 1 :])
        return self._plan_reply(
            ok=stop_reason == "plan_complete",
            log=log,
            stop_reason=stop_reason,
            stopped_at=stopped_at,
            remaining=remaining,
            frames=True,
            rewritten=fix_notes,
        )

    def _plan_policy_step(self, raw: Mapping[str, Any], entry: dict[str, Any]):
        """The ``policy`` op: hand back to the frozen policy, capped per step
        and per intervention."""
        n = max(1, min(int(raw.get("chunks", 1)), self._PLAN_POLICY_MAX_CHUNKS))
        used = int(self._round_policy_chunks)
        if used + n > self._PLAN_POLICY_MAX_TOTAL:
            n = max(0, self._PLAN_POLICY_MAX_TOTAL - used)
        if n <= 0:
            entry["error"] = (
                f"policy hand-back allowance for this intervention "
                f"({self._PLAN_POLICY_MAX_TOTAL} chunks) is used up; finish the repair "
                "with your own steps or answer fixed"
            )
            return {}, "policy_cap"
        if self._round_budget is not None and self._round_used + n > self._round_budget:
            n = max(0, int(self._round_budget) - int(self._round_used))
        if n <= 0:
            entry["error"] = "no budget left for a policy step"
            return {}, "budget"
        adv = self.harness_advance(num_chunks=n)
        self._round_used += n
        self._round_policy_chunks = used + n
        self._window_handbacks += 1
        self._repaired_since_handback = False
        entry.update(
            {
                "chunks": n,
                "policy_chunks_left": max(
                    0, self._PLAN_POLICY_MAX_TOTAL - self._round_policy_chunks
                ),
                "committed_timestep": adv.get("committed_timestep"),
                "policy_done": bool(adv.get("done")),
            }
        )
        return {"ok": True}, None

    def read_state(self) -> dict[str, Any]:
        """Model-facing proprioception.  NO oracle, NO success predicate."""
        state = self._proprio_state()
        state.pop("recent_chunks", None)
        return {
            "state": state,
            "arm_default": self._default_arm,
            "actions_budget": (int(self._round_budget) if self._round_budget is not None else None),
            "actions_used": int(self._round_used),
            "resets_left": int(MAX_RESETS - self._resets_used),
            "cartesian_blocked": bool(self._cartesian_blocked),
            "control_point": CONTROL_POINT,
        }

    def _capture_snapshot(self, tag):
        snapshot = super()._capture_snapshot(tag)
        episode = getattr(self, "_episode", None) or {}
        snapshot.update(
            {
                "step_count": int(getattr(self, "_step_count", 0)),
                "committed_timestep": int(episode.get("committed_timestep") or 0),
                "next_query_index": int(episode.get("next_query_index") or 0),
                "intervene_steps": int(self._intervene_steps),
            }
        )
        snapshot["act_log_len"] = len(getattr(self, "_act_log", None) or [])
        return snapshot

    def _apply_snapshot(self, snap):
        super()._apply_snapshot(snap)
        self._step_count = int(snap["step_count"])
        episode = getattr(self, "_episode", None)
        if episode is not None:
            episode["committed_timestep"] = int(snap["committed_timestep"])
            episode["next_query_index"] = int(snap["next_query_index"])
        self._intervene_steps = int(snap.get("intervene_steps", self._intervene_steps))
        # The policy keeps an observation window; after a rewind it describes
        # a future that did not happen.
        try:
            hook = getattr(self, "_reset_policy_after_rewind", None)
            if callable(hook):
                hook()
            else:
                self._policy().reset()
        except Exception:
            pass
