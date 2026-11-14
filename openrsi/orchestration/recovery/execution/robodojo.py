"""RoboDojo execution profile: budgets, policy delegation, plan execution and recovery."""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

from openrsi.config.control.robodojo import (
    INTERVENE_CHARGES_STEP_LIM,
    MAX_RESETS,
)
from openrsi.core.errors import PrimitiveExecutionError
from openrsi.integrations.benchmarks.control.robodojo import RoboDojoControlMixin
from openrsi.integrations.benchmarks.observations.robodojo import RoboDojoObservationMixin
from openrsi.integrations.benchmarks.state.robodojo import RoboDojoStateMixin
from openrsi.orchestration.recovery.planning.robodojo_rules import RoboDojoPlanRules


class RoboDojoExecutionMixin(
    RoboDojoPlanRules, RoboDojoStateMixin, RoboDojoObservationMixin, RoboDojoControlMixin
):
    _PLAN_OPS = {"move_to", "nudge", "lift", "rotate", "gripper", "retreat", "policy"}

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

    def _init_intervention_state(self) -> None:
        """Called from ``RoboDojoEnvService.__init__``."""
        from openrsi.config.intervention import PlanRules

        if not hasattr(self, "plan_rules"):
            self.plan_rules = PlanRules.from_environment(os.environ)
        self._round_budget: int | None = None
        self._round_used: int = 0
        self._round_index: int = 0
        self._round_token: str | None = None
        self._round_policy_chunks: int = 0
        self._allow_cosmos: bool = True
        self._judge_locked: bool = False
        self._judge_token: str | None = None
        self._resets_used: int = 0
        self._resets_this_window: int = 0
        self._window_snapshot: dict[str, Any] | None = None
        self._takeover_pose: dict[str, Any] | None = None
        self._window_faults: int = 0
        self._cartesian_blocked: bool = False
        self._intervene_steps: int = 0
        self._default_arm: str = os.environ.get("RD_DEFAULT_ARM", "right")
        self._ik_failures: int = 0

    def _intervention_rpc(self) -> dict[str, Any]:
        """Expose the recovery operations implemented by this host."""
        return {
            "harness_open_action_budget": self.harness_open_action_budget,
            "harness_close_action_budget": self.harness_close_action_budget,
            "harness_judge_lock": self.harness_judge_lock,
            "harness_judge_unlock": self.harness_judge_unlock,
            "harness_round_status": self.harness_round_status,
            "reset_window": self.reset_window,
            "execute_plan": self.execute_plan,
            "move_to": self.move_to,
            "nudge": self.nudge,
            "lift": self.lift,
            "rotate": self.rotate,
            "gripper": self.gripper,
            "retreat": self.retreat,
            "read_state": self.read_state,
            "render": self.render,
            "unproject": self.unproject,
            "restore_snapshot": self.restore_snapshot,
            "harness_checkpoint": self.harness_checkpoint,
            "harness_state_digest": self.harness_state_digest,
        }

    def _sim_action(self, action: Mapping[str, Any]) -> None:
        """Apply one control step that does NOT spend the policy's budget.

        ``take_action_batch`` increments ``take_action_cnt`` and then
        ``is_episode_end`` latches failure once it reaches ``step_lim``
        (``eval_env.py:472,958-962``).  Repair steps must not be charged there
        or the treatment arm pays for its own repairs and the paired
        comparison loses its meaning.  So: lift the limit for the duration of
        the call, restore the counter afterwards, and keep our own tally.

        The OTHER ``is_episode_end`` branch -- ``not self.success`` -- is left
        alone deliberately.  That is the task's own failure predicate, and a
        repair that irrecoverably breaks the task SHOULD latch.
        """
        env = self._require_env()
        before = int(env.take_action_cnt[0])
        saved_lim = env.step_lim
        if not INTERVENE_CHARGES_STEP_LIM:
            env.step_lim = int(saved_lim) + 1_000_000
        try:
            env.take_action(dict(action))
        finally:
            env.step_lim = saved_lim
            if not INTERVENE_CHARGES_STEP_LIM:
                env.take_action_cnt[0] = before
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
        self._round_token = str(control_token) if control_token else None
        self._allow_cosmos = bool(allow_cosmos)
        self._round_index = int(round_index) if round_index is not None else self._round_index + 1
        self._resets_this_window = 0
        self._window_faults = 0
        self._cartesian_blocked = False
        try:
            self._window_snapshot = self._capture_snapshot("window_open")
        except Exception as exc:  # rewind is a bonus, not a precondition
            self._window_snapshot = None
            self._log({"ts": time.time(), "method": "snapshot_failed", "error": repr(exc)})
        self._takeover_pose = self._capture_takeover_pose()
        return {
            "ok": True,
            "round_index": self._round_index,
            "round_budget": self._round_budget,
            "round_used": self._round_used,
            "allow_cosmos": self._allow_cosmos,
            "step_count": int(self._step_count),
            "token_required": self._round_token is not None,
            "reset_available": self._window_snapshot is not None,
            "resets_left": int(MAX_RESETS - self._resets_used),
            "objects_snapshotted": len((self._window_snapshot or {}).get("objects") or {}),
            # Non-empty = this task has cloth or fluid, whose real state a
            # pose snapshot cannot hold. A rewind here is PARTIAL.
            "objects_not_snapshottable": list(
                (self._window_snapshot or {}).get("unsnapshottable") or []
            ),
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

    def harness_round_status(self) -> dict[str, Any]:
        status: dict[str, Any] = {
            "round_index": self._round_index,
            "round_budget": self._round_budget,
            "round_used": self._round_used,
            "allow_cosmos": self._allow_cosmos,
            "step_count": int(self._step_count),
            "intervene_control_steps": int(self._intervene_steps),
        }
        if self._env is not None:
            status["oracle"] = self._oracle()
        return status

    def harness_checkpoint(self, tag: str = "manual") -> dict[str, Any]:
        """HARNESS ONLY: take a snapshot without opening a window.

        Exists for the determinism and snapshot-fidelity self-tests, which need
        to capture, run, restore and compare outside any intervention.
        """
        self._window_snapshot = self._capture_snapshot(str(tag))
        return {"ok": True, "tag": str(tag), "step_count": int(self._step_count)}

    def harness_state_digest(self) -> dict[str, Any]:
        """HARNESS ONLY: a comparable fingerprint of the whole simulated world.

        Exists to answer the two questions the paired design rests on, and that
        no amount of "the RPC returned ok" can answer:

          * **Snapshot fidelity** -- capture, disturb, rewind, compare. If the
            digest does not come back identical, ``reset_window`` is putting
            the policy back into a DIFFERENT world than the control arm saw,
            and every paired comparison is measuring the rewind instead of the
            intervention.
          * **Re-run determinism** -- rewind, replay the same chunks, compare.
            If a replay diverges, a matched control/treatment pair is not
            matched and the design needs unpaired statistics.

        Returns per-entity tensor checksums rather than the tensors: the scene
        state is megabytes, and what a test needs is "same or not, and if not,
        by how much".
        """
        scene = self._scene()
        env = self._require_env()
        state = scene.get_state()
        digest: dict[str, Any] = {}
        for kind, entities in (state or {}).items():
            if not isinstance(entities, Mapping):
                continue
            for name, fields in entities.items():
                if not isinstance(fields, Mapping):
                    continue
                for field, tensor in fields.items():
                    try:
                        arr = np.asarray(
                            tensor.detach().cpu() if hasattr(tensor, "detach") else tensor,
                            dtype=np.float64,
                        )
                    except Exception:
                        continue
                    digest[f"{kind}/{name}/{field}"] = {
                        "sum": round(float(np.nansum(arr)), 6),
                        "absmax": round(float(np.nanmax(np.abs(arr))) if arr.size else 0.0, 6),
                        "shape": list(arr.shape),
                    }
        for key, entry in self._capture_objects().items():
            for field, arr in entry.items():
                arr = np.asarray(arr, dtype=np.float64)
                digest[f"object/{key}/{field}"] = {
                    "sum": round(float(np.nansum(arr)), 6),
                    "absmax": round(float(np.nanmax(np.abs(arr))) if arr.size else 0.0, 6),
                    "shape": list(arr.shape),
                }
        obs = self._observation()
        return {
            "scene": digest,
            "unsnapshottable": self._unsnapshottable_objects(),
            "left_ee_pose": [round(float(v), 6) for v in self._ee_pose("left", obs)],
            "right_ee_pose": [round(float(v), 6) for v in self._ee_pose("right", obs)],
            "opening": {side: round(self._grip_norm(side, obs), 6) for side in ("left", "right")},
            "take_action_cnt": int(env.take_action_cnt[0]),
            "end_flag": bool(env.end_flag[0]),
            "success": bool(env.success[0]) if hasattr(env, "success") else None,
            "step_count": int(self._step_count),
            "committed_timestep": int((self._episode or {}).get("committed_timestep") or 0),
            "oracle": self._oracle(),
        }

    def restore_snapshot(self, which: str = "window") -> dict[str, Any]:
        """HARNESS ONLY: put the world back to the stored snapshot."""
        if which != "window" or not self._window_snapshot:
            return {"ok": False, "error": "no snapshot stored"}
        self._apply_snapshot(self._window_snapshot)
        return {
            "ok": True,
            "step_count": int(self._step_count),
            "tag": self._window_snapshot.get("tag"),
        }

    def reset_window(self) -> dict[str, Any]:
        """Rewind to the start of THIS intervention and refill the budget.

        Undoes only the model's own actions: the policy's state comes back
        exactly as it was when the window opened, so the control arm's
        trajectory is unaffected and no extra policy steps are granted.
        """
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
        self._resets_used += 1
        self._resets_this_window += 1
        self._round_used = 0
        self._round_policy_chunks = 0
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
            obs = self._observation()
            return {
                side: {
                    "pose": [float(v) for v in self._ee_pose(side, obs)],
                    "grip": float(self._grip_norm(side, obs)),
                }
                for side in ("left", "right")
            } | {"step_count": int(self._step_count)}
        except Exception:
            return None

    def _resolve_plan_target(self, target: Any) -> tuple[list[float], dict[str, Any]]:
        """A plan's ``target`` -> world xyz. Accepts what the prompt documents.

        PLAN_SPEC offers the judge two ways to aim, and the pixel form is the
        one it actually reaches for -- it is looking at a picture, not at a
        coordinate frame:

            {"xyz": [x, y, z]}
            {"pixel": [row, col], "camera": "primary"|"secondary"|"wrist", "dz": 0.05}

        The first draft here accepted only a bare 3-list, so the very first
        real Qwen intervention (2026-09-18, general_pickup ep0) died with
        ``TypeError: float() argument must be ... not 'dict'`` on a plan that
        was correct by the prompt's own rules, twice in a row, and the judge
        gave the episode up.

        A bare ``[x, y, z]`` is also accepted: harmless, and some plans write it.
        """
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
        if "pixel" not in target:
            raise PrimitiveExecutionError("target needs either 'xyz' or 'pixel'")
        try:
            row, col = (int(v) for v in target["pixel"])
        except Exception as exc:
            raise PrimitiveExecutionError("target.pixel must be [row, col]") from exc
        camera = str(target.get("camera") or "primary")
        hit = self.unproject(row=row, col=col, camera=camera)
        # unproject returns ``world_xyz``, not ``xyz``. Reading the wrong key
        # raises inside move_to and aborts the whole plan -- and pixel aiming
        # is the judge's most-used form.
        xyz = [float(v) for v in hit["world_xyz"]]
        dz = float(target.get("dz") or 0.0)
        xyz[2] += dz
        return xyz, {"from": "pixel", "pixel": [row, col], "camera": camera, "dz": dz}

    def execute_plan(self, plan: Any, max_steps: int = 8) -> dict[str, Any]:
        """Run a plan step by step, stopping at the first abort condition.

        Stop reasons, same vocabulary the driver's prompts already speak
        (``judge_driver_v7.sh:950-1000``): ``plan_complete``, ``budget``,
        ``closed_empty``, ``servo_missed``, ``move_clipped``, ``overshoot``,
        ``policy_cap``, ``episode_end``, ``error``.  ``contact`` is absent --
        this robot has no force sensor, and a fabricated one would make the
        model trust a signal that is not there.
        """
        self._require_env()
        if not isinstance(plan, (list, tuple)) or not plan:
            raise ValueError("plan must be a non-empty list of steps")
        if len(plan) > int(max_steps):
            raise ValueError(f"plan has {len(plan)} steps; at most {int(max_steps)} are allowed")

        log: list[dict[str, Any]] = []
        stop_reason = "plan_complete"
        stopped_at: int | None = None

        # Whole-plan gate first: nothing runs if the plan breaks a rule the
        # prompt promised the simulator enforces.
        bad = self._plan_gate(plan)
        if bad is not None:
            index, why = bad
            state = self._proprio_state()
            state.pop("recent_chunks", None)
            return {
                "ok": False,
                "executed": [
                    {
                        "step": index,
                        "op": str(plan[index].get("op")) if isinstance(plan[index], dict) else "?",
                        "error": why,
                    }
                ],
                "stop_reason": "error",
                "stopped_at": -1,
                "remaining": list(plan),
                "remaining_count": len(plan),
                "actions_used": int(self._round_used),
                "actions_budget": (
                    int(self._round_budget) if self._round_budget is not None else None
                ),
                "resets_left": int(MAX_RESETS - self._resets_used),
                "cartesian_blocked": bool(self._cartesian_blocked),
                "state": state,
                "frames": {},
            }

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
            arm = raw.get("arm")
            entry: dict[str, Any] = {"step": i, "op": op, "arm": self._side(arm)}
            try:
                grip = raw.get("gripper", "hold")
                if op == "move_to":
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
                else:  # policy hand-back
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

            entry.update({k: v for k, v in res.items() if k not in ("ok",)})
            entry["ok"] = bool(res.get("ok", True))
            log.append(entry)

            if res.get("closed_empty"):
                stop_reason, stopped_at = "closed_empty", i
                break
            if res.get("overshoot"):
                stop_reason, stopped_at = "overshoot", i
                break
            if op in ("move_to", "nudge", "lift", "rotate", "retreat") and not res.get("ok", True):
                stop_reason, stopped_at = (
                    ("move_clipped" if res.get("clipped") else "servo_missed"),
                    i,
                )
                break
            if bool(self._require_env().end_flag[0]):
                stop_reason, stopped_at = "episode_end", i
                break
            if self._round_budget is not None and self._round_used >= self._round_budget:
                stop_reason, stopped_at = "budget", i
                break

        remaining = [] if stopped_at is None else list(plan[stopped_at + 1 :])
        state = self._proprio_state()
        state.pop("recent_chunks", None)
        return {
            "ok": stop_reason == "plan_complete",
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
            # Pixels, not paths: rex.py stitches the three views into one
            # montage client-side (rex.py:273-289) and only then writes a file.
            "frames": self.render()["rgb"],
        }

    def _plan_policy_step(self, raw: Mapping[str, Any], entry: dict[str, Any]):
        """The ``policy`` op: hand back to the frozen policy for a few chunks.

        Capped twice -- per step and per intervention -- for the reason the
        RoboCasa runs found the hard way: a judge that can hand back without
        limit stops repairing and just re-runs the policy until something
        changes, which is not an intervention.
        """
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
        return snapshot

    def _apply_snapshot(self, snap):
        super()._apply_snapshot(snap)
        self._step_count = int(snap["step_count"])
        episode = getattr(self, "_episode", None)
        if episode is not None:
            episode["committed_timestep"] = int(snap["committed_timestep"])
            episode["next_query_index"] = int(snap["next_query_index"])
        self._intervene_steps = int(snap.get("intervene_steps", self._intervene_steps))
        # The policy server keeps its own observation window; after a rewind
        # that window describes a future that no longer happened.
        try:
            self._policy().reset()
        except Exception:
            pass
