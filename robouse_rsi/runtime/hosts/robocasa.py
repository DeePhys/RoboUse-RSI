# Copyright 2026 The RPent Authors.
# SPDX-License-Identifier: Apache-2.0
# Adapted from Spotter by RoboUse-RSI contributors.

"""Serve RoboCasa policy and recovery calls on the simulator thread."""

from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from robouse_rsi.config.execution.control.robocasa import (
    AIM_MAX_STEPS,
    COSMOS_SEED_ORIGIN,
    DEFAULT_RENDER_SIZE,
    GRIP_NOTEMPTY_W,
    MAX_RESETS,
)
from robouse_rsi.config.orchestration.intervention import PlanRules
from robouse_rsi.evaluation.recovery import anchors as snapshot_bridge
from robouse_rsi.execution.actions import candidates as cosmos_call
from robouse_rsi.execution.actions.candidates_run import ChunkResult, run_best_of_k_closed_loop
from robouse_rsi.execution.recovery.robocasa import RoboCasaExecutionMixin
from robouse_rsi.integrations.benchmarks.codecs.robocasa import to_environment_action
from robouse_rsi.integrations.benchmarks.control.robocasa import RecoveryPrimitives
from robouse_rsi.integrations.benchmarks.control.robocasa_support import (
    AimStepCap,
    EpisodeStepBudgetExhausted,
    _DirectEnvHandle,
    _grip_empty_w_for,
)
from robouse_rsi.integrations.benchmarks.observations.robocasa_service import (
    RoboCasaObservationMixin,
)
from robouse_rsi.integrations.benchmarks.rendering import robocasa as render_guard
from robouse_rsi.integrations.benchmarks.robocasa_factory import TASK_MAX_STEPS
from robouse_rsi.integrations.transport.http_rpc import (
    MainThreadServeMixin,
    RpcFacade,
    configure_egl_device,
)
from robouse_rsi.runtime.launch.ports import pick_port


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _summarize(value: Any, *, depth: int = 0) -> Any:
    """Log-friendly rendering of an argument: arrays become shape/dtype tags."""
    if isinstance(value, np.ndarray):
        return f"<ndarray {list(value.shape)} {value.dtype}>"
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if isinstance(value, str):
        return value if len(value) <= 120 else value[:117] + "..."
    if depth >= 2:
        return f"<{type(value).__name__}>"
    if isinstance(value, Mapping):
        return {str(k): _summarize(v, depth=depth + 1) for k, v in list(value.items())[:12]}
    if isinstance(value, (list, tuple)):
        return [_summarize(v, depth=depth + 1) for v in value[:12]]
    return f"<{type(value).__name__}>"


class RecoveryEnvService(
    RoboCasaObservationMixin, RoboCasaExecutionMixin, MainThreadServeMixin, RpcFacade
):
    """Holds exactly one RoboCasa env, restored to one failure anchor."""

    def __init__(
        self,
        *,
        anchors_jsonl: Path | None,
        output_dir: Path,
        run_id: str,
        log_path: Path,
        policy_endpoint: str | None = None,
        render_size: int = DEFAULT_RENDER_SIZE,
        debug_resets: int = 0,
        policy_family: str = "cosmos",
        step_budget_scale: float = 1.0,
    ) -> None:
        self.plan_rules = PlanRules.from_environment(os.environ)
        self._anchors_jsonl = Path(anchors_jsonl) if anchors_jsonl else None
        self._output_dir = Path(output_dir)
        self._run_id = run_id
        self._log_path = Path(log_path)
        self._policy_endpoint = policy_endpoint
        self._render_size = int(render_size)
        # The policy family sets chunk length, action dimension and best-of-K width. Both families share the protocol (/v1/infer
        # returning InferenceResponse); only these three numbers differ, so one service runs both.
        if policy_family not in ("cosmos", "pi05"):
            raise ValueError(f"unknown policy_family {policy_family!r}")
        self._policy_family = str(policy_family)
        # The same budget scale applies to both arms of the experiment.
        if not 0.1 <= float(step_budget_scale) <= 5.0:
            raise ValueError("step_budget_scale must be in [0.1, 5.0]")
        self._step_budget_scale = float(step_budget_scale)
        # GL render guard (benchmark/render_guard.py): patches robosuite so the render
        # context leaked by robocasa's hard reset cannot kill the live EGL context when the GC
        # collects it, and checks every frame handed out. Default-on; RENDER_GUARD=0 disables.
        render_guard.install()
        render_guard.set_logger(self._log)

        self._env: Any = None
        self._cfg: Any = None
        self._env_key: tuple[Any, ...] | None = None
        self._anchor: dict[str, Any] | None = None
        self._failure: Any = None
        self._call_seq: int = 0
        self._instance_nonce: str = f"{os.getpid():05d}{int(time.time()) % 100000:05d}"
        # The judge must see "what the policy itself did". The second-round prompt had only one overview image:
        # the model knew neither which commands the policy issued nor where/at which step the last empty grasp happened,
        # so it guessed from four 256px images and restarted the object search far away every time.
        # Both buffers are cleared in harness_episode_begin and live for one episode.
        self._act_log: list[dict[str, Any]] = []
        self._grasp_events: list[dict[str, Any]] = []
        # Points the end effector has visited. move_to's long-range allowance only honors these: the arm really was there,
        # so going back retraces the path rather than teleporting.
        self._waypoints: list[dict[str, Any]] = []
        # Snapshot taken when the intervention window opens. reset = restore this state and re-issue an action budget,
        # at most MAX_RESETS per episode. It only undoes the VLM's own actions; the policy side is identical to no intervention.
        self._window_snapshot: dict[str, Any] | None = None
        self._last_action_poses: dict[int, tuple[np.ndarray, np.ndarray]] | None = None
        self._resets_used: int = 0
        # Collision records stay on the harness side for post-hoc stats and are never returned to the model (see _finish_action).
        self._collateral_log: list[dict[str, Any]] = []
        self._resets_this_window: int = 0
        # Debug mode: lets the model roll back itself, at most debug_resets times. 0 = off (default).
        # Outside debug the model cannot roll back -- a failed grasp on a real robot cannot be rewound, only rescued from a worse state.
        # Enabling it lets exploration run controlled comparisons on the same failure state (change one variable, try again);
        # the resulting lessons must be labeled as obtained with rollback available.
        self._debug_resets_budget: int = int(debug_resets)
        self._debug_resets_used: int = 0
        # Round budget (rounds experiment): the harness uses harness_round_begin to roll back and set this round's action cap;
        # each model-side primitive (nudge/move_to/lift/gripper/call_cosmos) costs one. Once spent, calls are rejected
        # and the harness decides to roll back into the next round -- the model cannot roll back and does not see who triggers round boundaries.
        self._round_budget: int | None = None
        self._round_used: int = 0
        self._round_index: int = 0
        # End-effector pose and gripper aperture at the moment this intervention took over. The retreat primitive returns here -- a
        # "soft undo" a real robot can also do: put the hand back where the policy itself had been, without touching the scene.
        self._takeover_pose: dict[str, Any] | None = None
        # Number of servo faults in this intervention (servo_missed / overshoot / move_clipped), used by _repair_gate.
        self._window_faults: int = 0
        # End-effector pose/gripper at the start of each policy chunk (this episode), plus the approach pose before the latest empty grasp.
        # retreat(to="pre_grasp") returns to the latter: a point the policy reached during a normal approach, so handing back
        # from there lets the policy redo its own grasp; the takeover point is where it withdrew after failing.
        self._pose_hist: list[dict[str, Any]] = []
        self._pre_grasp_pose: dict[str, Any] | None = None
        # Token for closing the intervention window. The harness hands out a random string on open and must present it on close.
        # Without it, "close budget" would be a backdoor the model could call itself: one call zeroes the budget,
        # the privilege gate in _dispatch goes away, and the oracle becomes readable. See _dispatch.
        self._round_token: str | None = None
        # Judging-round lock. The budget is closed during judging, so the _round_budget gate alone leaves it unguarded --
        # the judge still has Bash and the endpoint address then. The driver locks/unlocks around each judging call,
        # and unlocking needs the token. While locked, as while the budget is open, privileged methods are rejected.
        self._judge_locked: bool = False
        self._judge_token: str | None = None
        # judge experiment: call_cosmos is disabled during interventions. Allowing it would give the treatment arm free extra
        # policy steps (call_cosmos does not advance the episode's step clock itself; each step in a window is counted by
        # _raw_step, but it is still a policy call off the seed schedule), making the comparison with the control arm unfair.
        self._allow_cosmos: bool = True
        # Charge simulator steps to the episode throughout a judge window, including policy
        # hand-backs. Both paths update the same committed-step count.
        self._charge_clock: bool = False
        self._restored: snapshot_bridge.RestoredAnchor | None = None
        self._raw_obs: Mapping[str, Any] | None = None
        self._policy_obs: Mapping[str, np.ndarray] | None = None
        self._step_count = 0
        self._primitives: RecoveryPrimitives | None = None
        # The service owns the Cosmos RNG draw; see _next_cosmos_seed_base.
        self._cosmos_seed_cursor = 0
        # Where a generated failure sits in its episode's step budget. 0 for a
        # scripted failure (its setup steps are not episode steps); the real
        # committed timestep for one produced by run_episode_to_failure.
        self._failure_origin_timestep = 0
        # Bookkeeping for the full-episode harness loop (task/seed/episode index
        # /instruction/query cursor), so resume_episode can continue the SAME
        # episode rather than starting a new deterministic schedule.
        self._episode: dict[str, Any] | None = None

        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        super().__init__()

    # RPC plumbing
    def _register_rpc(self) -> None:
        self._rpc.update(
            {
                # Model-facing operations.
                "read_state": self.read_state,
                "render": self.render,
                "unproject": self.unproject,
                "move_to": self.move_to,
                "lift": self.lift,
                "gripper": self.gripper,
                "rotate": self.rotate,
                "reset_window": self.reset_window,
                "execute_plan": self.execute_plan,
                "call_cosmos": self.call_cosmos,
                "env_meta": self.env_meta,
                # -- harness-only (cli/commands/tools.py) --------------------------
                # Orchestration: building/rewinding the state under study.
                "restore_snapshot": self.restore_snapshot,
                "make_failure": self.make_failure,
                "reset_to_failure": self.reset_to_failure,
                "nudge": self.nudge,
                "debug_reset": self.debug_reset,
                "harness_round_begin": self.harness_round_begin,
                "harness_episode_begin": self.harness_episode_begin,
                "harness_release_env": self.harness_release_env,
                "harness_quit": self.harness_quit,
                "harness_open_action_budget": self.harness_open_action_budget,
                "harness_close_action_budget": self.harness_close_action_budget,
                "harness_judge_lock": self.harness_judge_lock,
                "harness_judge_unlock": self.harness_judge_unlock,
                "harness_advance": self.harness_advance,
                "harness_round_status": self.harness_round_status,
                "reset_step_counter": self.reset_step_counter,
                "run_episode_to_failure": self.run_episode_to_failure,
                "resume_episode": self.resume_episode,
                # Privileged scoring: the oracle the model must never see.
                "harness_env_meta": self.harness_env_meta,
                "harness_read_state_privileged": self.harness_read_state_privileged,
                "harness_oracle_grasp": self.harness_oracle_grasp,
                # Batch unprojection is a harness convenience (a model asks
                # about a handful of pixels, one at a time, like a VLM would).
                "unproject_batch": self.unproject_batch,
            }
        )

    def _log(self, record: Mapping[str, Any]) -> None:
        line = json.dumps(record, default=str, sort_keys=True)
        with self._log_path.open("a") as stream:
            stream.write(line + "\n")

    # Enforce privileged-method access at the RPC boundary while the model controls the
    # environment. Keep budget closure callable.
    _PRIVILEGED_METHODS = frozenset(
        {
            "harness_read_state_privileged",
            "harness_oracle_grasp",
            "harness_env_meta",
            "harness_advance",
            "harness_episode_begin",
            "harness_release_env",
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
            "harness_quit",
        }
    )

    def _dispatch(self, method: str, args: tuple, kwargs: dict) -> Any:
        """Time and record each RPC call except readiness probes."""
        if method == "healthz":
            return super()._dispatch(method, args, kwargs)
        # Action budget open = the model is driving; judging lock held = the model is looking. In either case
        # every privileged method is rejected.
        if (self._round_budget or self._judge_locked) and method in self._PRIVILEGED_METHODS:
            raise PermissionError(
                f"{method} is a harness-only method and is refused while the model "
                "holds the action budget; the model may use only proprioception, "
                "images and the movement primitives."
            )
        started = time.monotonic()
        record: dict[str, Any] = {
            "ts": _utc_now(),
            "method": method,
            "args": _summarize(list(args)),
            "kwargs": _summarize(dict(kwargs)),
            "anchor_id": self._restored.anchor_id if self._restored else None,
            "step_count": self._step_count,
        }
        try:
            result = super()._dispatch(method, args, kwargs)
        except Exception as exc:
            record.update(
                {
                    "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3),
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            self._log(record)
            raise
        record.update(
            {
                "elapsed_ms": round((time.monotonic() - started) * 1000.0, 3),
                "ok": True,
                "error": None,
            }
        )
        self._log(record)
        return result

    def close(self) -> None:
        if self._env is not None:
            try:
                self._env.close()
            except Exception:
                pass
            self._env = None

    # internal env helpers
    def _require_env(self) -> Any:
        """Require a live environment for both restored and freshly scripted failure states."""
        if self._env is None:
            raise RuntimeError(
                "no env loaded: the harness must call run_episode_to_failure "
                "(preferred), make_failure, or restore_snapshot first"
            )
        return self._env

    def _current_task(self) -> str:
        """Task name, whichever entry point produced the current state."""
        if self._restored is not None:
            return str(self._restored.task)
        if self._failure is not None:
            return str(self._failure.task)
        episode_state = getattr(self, "_episode", None)
        # harness_episode_begin sets only _episode.
        if episode_state and episode_state.get("task"):
            return str(episode_state["task"])
        raise RuntimeError("no state loaded: call make_failure or restore_snapshot")

    def _origin_timestep(self) -> int:
        """Return the episode's budget origin. Restored and policy-generated failures retain
        their committed timestep. Scripted setup starts recovery at zero.
        """
        if self._restored is not None:
            return int(self._restored.query_timestep)
        return int(self._failure_origin_timestep)

    def _current_instruction(self) -> str:
        """Return the current episode's task instruction verbatim for Cosmos policy calls."""
        if self._restored is not None:
            return str(self._restored.task_description)
        if self._failure is not None:
            return str(self._failure.instruction)
        raise RuntimeError("no state loaded: call make_failure or run_episode_to_failure")

    def _next_cosmos_seed_base(self, count: int) -> int:
        """Reserve consecutive policy seeds from the service counter so comparisons follow a
        reproducible schedule.
        """
        base = COSMOS_SEED_ORIGIN + self._cosmos_seed_cursor
        self._cosmos_seed_cursor += max(1, int(count))
        return base

    def _next_call_seq(self) -> int:
        self._call_seq += 1
        return self._call_seq

    def _state_id(self) -> str:
        """Stable id for the state being explored, for request ids and logs.

        A restored anchor has an anchor_id; a generated failure has none, so it
        is identified by task+mode instead.
        """
        if self._restored is not None:
            return str(self._restored.anchor_id)
        if self._failure is not None:
            return f"{self._failure.task}-{self._failure.mode}"
        return "unloaded"

    def _refresh_observation(self) -> None:
        """Re-read the env's observation into the service's caches."""
        from robouse_rsi.integrations.benchmarks.observations.robocasa import prepare_observation

        env = self._env
        getter = getattr(env, "_get_observations", None)
        if not callable(getter):
            raise RuntimeError("RoboCasa environment lacks _get_observations")
        try:
            raw = getter(force_update=True)
        except TypeError:
            raw = getter()
        self._raw_obs = raw
        self._policy_obs = prepare_observation(raw, self._cfg.flip_images)

    def _episode_steps_left(self) -> int | None:
        """Steps left on the episode's clock (the budget harness_advance enforces); None without one."""
        episode_state = self._episode
        if not episode_state:
            return None
        budget = int(
            episode_state.get("max_steps") or self._task_max_steps(str(episode_state["task"]))
        )
        return budget - int(episode_state["failure_committed_timestep"])

    def _raw_step(self, flat_action: np.ndarray) -> Any:
        """Step an environment-sized action, update caches and charge the episode clock when
        an intervention window is active.
        """
        from robouse_rsi.integrations.benchmarks.observations.robocasa import prepare_observation

        env = self._require_env()
        charge = bool(self._charge_clock) and self._episode is not None
        if charge:
            left = self._episode_steps_left()
            if left is not None and left <= 0:
                episode_state = self._episode
                raise EpisodeStepBudgetExhausted(
                    f"the episode's step budget is used up ({int(episode_state['failure_committed_timestep'])} of "
                    f"{int(episode_state['failure_committed_timestep']) + left} steps, your own moves included); "
                    "nothing more can run in this episode"
                )
        cap = getattr(self, "_aim_cap_at", None)
        if cap is not None and self._step_count >= cap:
            raise AimStepCap(f"aim used its {AIM_MAX_STEPS} steps")
        flat_action = np.array(flat_action, dtype=np.float64)
        if getattr(self, "_grip_hold", False):
            flat_action[6] = (
                1.0  # hand-back with the gripper held shut (primitives.GRIPPER_INDEX, +1 = close)
            )
        raw, _reward, _done, _info = env.step(flat_action)
        self._raw_obs = raw
        self._policy_obs = prepare_observation(raw, self._cfg.flip_images)
        if self._guard_observation("step"):
            raw = self._raw_obs  # re-rendered (same simulator state; only the images changed)
        self._step_count += 1
        if charge:
            episode_state = self._episode
            episode_state["failure_committed_timestep"] = (
                int(episode_state["failure_committed_timestep"]) + 1
            )
            # harness_advance keeps these two equal at the end of every call; so does this.
            self._failure_origin_timestep = int(episode_state["failure_committed_timestep"])
        return raw

    # render guard glue (benchmark/render_guard.py)
    def _guard_meta(self) -> dict[str, Any]:
        episode_state = self._episode or {}
        return {
            "episode": f"{episode_state.get('task')}:{episode_state.get('seed')}:{episode_state.get('episode_index')}"
            if episode_state
            else None,
            "t": int(episode_state.get("failure_committed_timestep", self._step_count))
            if episode_state
            else int(self._step_count),
        }

    def _guard_frames(self, size: int, *, where: str) -> dict[str, np.ndarray]:
        """``render_camera_512`` behind the render guard: garbage frames are re-rendered after
        re-binding / rebuilding / recreating the offscreen context (see render_guard.py)."""
        from robouse_rsi.evaluation.recovery.diagnostic import render_camera_512

        env = self._require_env()
        flip = self._cfg.flip_images
        return render_guard.guarded_render(
            env,
            lambda: render_camera_512(env, flip_images=flip, size=int(size)),
            where=where,
            meta=self._guard_meta(),
        )

    def _guard_observation(self, where: str) -> bool:
        """The policy's own camera observations come from the same offscreen context. If they carry
        the garbage signature, re-render them (``_get_observations(force_update=True)``: no physics
        step, same simulator state) through the guard's recovery ladder. Returns True if re-rendered."""
        if not render_guard.ENABLED or self._raw_obs is None:
            return False
        images = render_guard.obs_images(self._raw_obs)
        if not images:
            return False
        if render_guard.VERBOSE:
            render_guard._emit(
                {
                    "event": "obs",
                    "where": where,
                    "stats": render_guard._stats_str(images),
                    **self._guard_meta(),
                }
            )
        if not render_guard.frames_look_bad(images):
            return False
        env = self._require_env()

        def rerender() -> dict[str, np.ndarray]:
            self._refresh_observation()
            return render_guard.obs_images(self._raw_obs)

        render_guard.guarded_render(env, rerender, where=f"obs/{where}", meta=self._guard_meta())
        return True

    # endpoints
    def harness_env_meta(self) -> dict[str, Any]:
        """FULL description of what this process holds -- ``object_name`` included.

        Harness-only. ``env_meta`` below is the model-facing subset.
        """
        return {
            "run_id": self._run_id,
            "render_guard": render_guard.counters(),
            "anchors_jsonl": str(self._anchors_jsonl) if self._anchors_jsonl else None,
            "anchor_id": self._restored.anchor_id if self._restored else None,
            "state_id": self._state_id(),
            "debug_resets_left": max(0, self._debug_resets_budget - self._debug_resets_used),
            "actions_left_this_round": (
                None
                if self._round_budget is None
                else max(0, self._round_budget - self._round_used)
            ),
            "mode": (
                "anchor"
                if self._restored is not None
                else (self._failure.mode if self._failure is not None else None)
            ),
            "task": (
                self._restored.task
                if self._restored
                else (self._failure.task if self._failure else None)
            ),
            "instruction": (
                self._restored.task_description
                if self._restored
                else (self._failure.instruction if self._failure else None)
            ),
            "object_name": (
                self._restored.object_name
                if self._restored
                else (self._failure.object_name if self._failure else None)
            ),
            "state_sha256": self._restored.state_sha256 if self._restored else None,
            "origin_timestep": self._origin_timestep()
            if (self._restored is not None or self._failure is not None)
            else None,
            "episode": dict(self._episode) if self._episode else None,
            "step_count": self._step_count,
            "render_size": self._render_size,
            "policy_endpoint": self._policy_endpoint,
            "policy_family": self._policy_family,
            "step_budget_scale": self._step_budget_scale,
            "action_dim": int(self._env.action_dim) if self._env is not None else None,
            "cosmos_seed_cursor": int(self._cosmos_seed_cursor),
        }

    def env_meta(self) -> dict[str, Any]:
        """Return public episode metadata. The target object's simulator identity is reserved
        for scoring.
        """
        full = self.harness_env_meta()
        return {
            key: value
            for key, value in full.items()
            if key not in ("object_name", "state_sha256", "episode", "anchors_jsonl")
        }

    def restore_snapshot(
        self,
        anchor_id: str,
        anchors_jsonl: str | None = None,
    ) -> dict[str, Any]:
        """Restore the failure anchor via the snapshot bridge and verify its simulator state
        hash.
        """
        path = Path(anchors_jsonl) if anchors_jsonl else self._anchors_jsonl
        if path is None:
            raise ValueError("no anchors.jsonl: pass anchors_jsonl or launch with --anchors-jsonl")
        anchor = snapshot_bridge.find_anchor(path, anchor_id)
        key = (
            str(anchor["task"]),
            int(anchor["env_seed"]),
            int(anchor["episode_index"]),
            str(anchor.get("obj_instance_split", "B")),
        )
        if self._env is None:
            self._env, self._cfg = snapshot_bridge.build_env(
                anchor, run_id=self._run_id, output_dir=self._output_dir
            )
            render_guard.reap_leaked_contexts(self._env)
            self._env_key = key
        elif key != self._env_key:
            raise RuntimeError(
                f"this process holds an env for {self._env_key}; anchor {anchor_id!r} "
                f"needs {key}. Start a second env_service on the next port."
            )

        restored = snapshot_bridge.restore(self._env, self._cfg, anchor)
        self._anchor = dict(anchor)
        self._restored = restored
        self._policy_obs = restored.policy_observation
        self._refresh_observation()
        self._step_count = 0
        # A restore teleports the arm; the jacobian was calibrated somewhere else.
        if self._primitives is not None:
            self._primitives.invalidate_calibration()
        return {
            "anchor_id": restored.anchor_id,
            "task": restored.task,
            "instruction": restored.task_description,
            "object_name": restored.object_name,
            "state_sha256": restored.state_sha256,
            "origin_timestep": restored.query_timestep,
            "step_count": self._step_count,
        }

    def make_failure(
        self,
        task: str,
        seed: int = 901,
        episode_index: int = 0,
        mode: str = "scripted",
        miss_offset_m: float = 0.035,
        obj_instance_split: str = "B",
    ) -> dict[str, Any]:
        """Build a fresh in-process environment and generate a scripted failure there so
        recovery reuses the same scene objects.
        """
        if mode != "scripted":
            raise NotImplementedError(
                f"RoboCasa failure generation mode {mode!r} is not implemented; use 'scripted'"
            )

        from robouse_rsi.evaluation.recovery import failure as ff

        if self._env is not None:
            raise RuntimeError(
                "this process already holds an env; make_failure builds a fresh one. "
                "Start another env_service on the next port."
            )
        self._build_fresh_env(task, seed, episode_index, obj_instance_split)
        self._refresh_observation()

        state = ff.make_scripted_failure(
            self._env,
            self._cfg,
            self._primitives,
            task=task,
            miss_offset_m=float(miss_offset_m),
        )
        self._failure = state
        # A scripted miss is not part of any episode: its setup steps are not
        # episode steps, so the recovery budget starts at 0 and there is no
        # episode to resume. run_episode_to_failure sets both of these properly.
        self._failure_origin_timestep = 0
        self._episode = None
        self._refresh_observation()
        self._step_count = 0
        self._primitives.invalidate_calibration()
        return {
            "task": state.task,
            "instruction": state.instruction,
            "object_name": state.object_name,
            "mode": state.mode,
            "detail": state.detail,
            "step_count": self._step_count,
        }

    def debug_reset(self) -> dict[str, Any]:
        """Rewind only when debug resets are enabled and their per-run allowance remains."""
        if self._debug_resets_budget <= 0:
            raise RuntimeError(
                "reset is not available: this service was not started with --debug-resets. "
                "A real robot cannot rewind; continue from the current state."
            )
        if self._debug_resets_used >= self._debug_resets_budget:
            raise RuntimeError(
                f"debug reset budget exhausted ({self._debug_resets_used}/"
                f"{self._debug_resets_budget}); continue from the current state."
            )
        self._debug_resets_used += 1
        out = self.reset_to_failure()
        out["debug_resets_used"] = self._debug_resets_used
        out["debug_resets_left"] = self._debug_resets_budget - self._debug_resets_used
        return out

    # Per-action snapshots and contact reporting during an intervention
    # Human review twice recorded "the intervention knocked over the container next to it". The model needs to know it hit
    # something, but not by reading all rigid-body poses (a real robot has no such sensor) -- what it gets back is the wrist
    # contact force, a single proprioceptive quantity; pose differences stay on the harness side for post-hoc stats.
    # The fallback is reset_window: return to before this intervention started; corrections from earlier windows are unaffected.

    def reset_window(self) -> dict[str, Any]:
        """Restore the state captured at intervention start and renew its action budget within
        the episode reset limit.
        """
        from robouse_rsi.evaluation.recovery import failure as ff

        env = self._require_env()
        if self._round_budget is None or self._round_budget <= 0:
            return {"ok": False, "error": "not inside an intervention window; nothing to rewind"}
        if self._resets_used >= MAX_RESETS:
            return {
                "ok": False,
                "error": f"no resets left this episode (used {MAX_RESETS})",
                "resets_used": int(self._resets_used),
            }
        entry = self._window_snapshot
        if not entry or entry.get("snapshot") is None:
            return {
                "ok": False,
                "error": "the snapshot for this window was not captured; cannot rewind",
            }
        obs = ff.restore(env, self._cfg, entry["snapshot"])
        self._policy_obs = dict(obs)
        self._refresh_observation()
        self._step_count = int(entry.get("step_count", self._step_count))
        self._resets_used += 1
        self._resets_this_window += 1
        self._round_used = 0
        self._round_policy_chunks = 0
        self._window_faults = 0
        self._last_action_poses = None
        if self._primitives is not None:
            self._primitives.invalidate_calibration()
        return {
            "ok": True,
            "note": "rewound to the start of this intervention; action budget refilled",
            "actions_budget": int(self._round_budget),
            "actions_used": 0,
            "resets_used": int(self._resets_used),
            "resets_left": int(MAX_RESETS - self._resets_used),
            # the episode clock is not rewound: the driver prints these in the replan prompt
            **self._policy_clock(),
        }

    def _spend_action(self, name: str) -> None:
        """Charge one model-side action against the current round budget (if any)."""
        if self._round_budget is None:
            return
        if self._round_used >= self._round_budget:
            raise RuntimeError(
                f"round action budget exhausted ({self._round_used}/{self._round_budget}): "
                "this round is over. Stop calling actions and write your summary."
            )
        self._round_used += 1
        self._push_undo(name)

    def harness_open_action_budget(
        self,
        budget: int,
        allow_cosmos: bool = True,
        round_index: int | None = None,
        control_token: str | None = None,
    ) -> dict[str, Any]:
        """HARNESS ONLY: open the action budget only, **without rolling back** (the judge experiment's intervention window).

        The only difference from ``harness_round_begin`` is that it does not call ``reset_to_failure``: in the judge
        experiment the intervention happens mid-trajectory, so rolling back would also erase what needs fixing.
        """
        self._round_budget = int(budget)
        self._round_used = 0
        self._round_policy_chunks = 0
        self._round_token = str(control_token) if control_token else None
        self._allow_cosmos = bool(allow_cosmos)
        self._round_index = int(round_index) if round_index is not None else self._round_index + 1
        self._resets_this_window = 0
        self._last_action_poses = None
        self._window_snapshot = None
        # From here until close, every step the judge takes is a step of the episode.
        self._charge_clock = self._episode is not None
        from robouse_rsi.evaluation.recovery import failure as ff

        episode_state = self._episode or {}
        try:
            self._window_snapshot = {
                "action": "window_open",
                "snapshot": ff.capture(
                    self._require_env(),
                    self._cfg,
                    task=str(episode_state.get("task", "")),
                    instruction=str(episode_state.get("instruction", "")),
                    object_name=None,
                    mode="reset",
                    detail={"action": "window_open"},
                ),
                "poses": self._free_body_poses(),
                "step_count": int(self._step_count),
            }
        except Exception:
            self._window_snapshot = None
        self._takeover_pose = self._capture_takeover_pose()
        self._window_faults = 0
        # Note: do not return harness_round_status() here -- it carries the privileged success predicate
        # (harness_oracle_grasp). The return value of opening a window is only one driver variable away from the model,
        # so return only this window's bookkeeping.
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
        }

    def harness_close_action_budget(self, control_token: str | None = None) -> dict[str, Any]:
        """Close the intervention budget. Exempt this call from the privileged-method gate so
        an open window can always be closed.
        """
        if self._round_token and str(control_token or "") != self._round_token:
            raise PermissionError(
                "closing the action budget requires the harness control token issued "
                "when the window was opened; this is a harness-only operation."
            )
        used = self._round_used
        self._round_token = None
        self._round_budget = 0
        self._charge_clock = False
        self._allow_cosmos = True
        resets = self._resets_this_window
        self._resets_this_window = 0
        self._window_snapshot = None
        self._last_action_poses = None
        return {
            "ok": True,
            "actions_used": int(used),
            "resets": int(resets),
            "resets_used_total": int(self._resets_used),
        }

    def harness_judge_lock(self, control_token: str | None = None) -> dict[str, Any]:
        """Lock privileged methods during a judging round, including rounds that grant
        observation access without an action budget.
        """
        self._judge_locked = True
        self._judge_token = str(control_token) if control_token else None
        return {"ok": True, "judge_locked": True, "token_required": self._judge_token is not None}

    def harness_judge_unlock(self, control_token: str | None = None) -> dict[str, Any]:
        """HARNESS ONLY: end the judging round. Raises PermissionError on a token mismatch."""
        if self._judge_token and str(control_token or "") != self._judge_token:
            raise PermissionError(
                "unlocking the judge turn requires the harness control token issued "
                "when it was locked; this is a harness-only operation."
            )
        self._judge_locked = False
        self._judge_token = None
        return {"ok": True, "judge_locked": False}

    def harness_round_begin(self, budget: int, round_index: int | None = None) -> dict[str, Any]:
        """HARNESS ONLY: rewind to the failure snapshot and open a fresh action budget."""
        out = self.reset_to_failure()
        self._round_budget = int(budget)
        self._round_used = 0
        self._round_policy_chunks = 0
        self._round_index = int(round_index) if round_index is not None else self._round_index + 1
        self._allow_cosmos = True
        out.update(self.harness_round_status())
        return out

    def harness_round_status(self) -> dict[str, Any]:
        """HARNESS ONLY: round bookkeeping plus the privileged success predicate."""
        status: dict[str, Any] = {
            "round_index": self._round_index,
            "round_budget": self._round_budget,
            "round_used": self._round_used,
            "allow_cosmos": self._allow_cosmos,
            "step_count": int(self._step_count),
        }
        if self._env is not None:
            status.update(self.harness_oracle_grasp())
        return status

    def reset_to_failure(self) -> dict[str, Any]:
        """Restore the captured failure state in the same environment and verify the restored
        observation.
        """
        from robouse_rsi.evaluation.recovery import failure as ff

        if self._failure is None:
            raise RuntimeError("no failure state: call make_failure first")
        self._require_env()
        ff.restore(self._env, self._cfg, self._failure)
        self._refresh_observation()
        self._step_count = 0
        if self._primitives is not None:
            self._primitives.invalidate_calibration()
        return {"ok": True, "task": self._failure.task, "step_count": self._step_count}

    # Depth-guided grasping uses the robot's cameras and charges each motion to the episode
    # budget.
    _AIM_ENTRY_KEYS = (
        "result",
        "how",
        "chosen",
        "blobs",
        "plane_z",
        "target_xyz",
        "yaw_deg",
        "final_dist_m",
        "width_after_close_mm",
        "width_after_lift_mm",
        "sim_steps",
        "blobs_dropped",
        "views",
        "look_xyz",
        "looked_twice",
        "relooked",
        "hint_xyz",
        "tilt_deg",
        "tilt_after_deg",
        "tilt_error",
    )
    _AIM_OK = ("held",)

    # Execute a sequence of operations per judge request. Return control at checkpoints and
    # abort conditions so the judge can inspect the result.

    # Primitives allowed in a plan, with their parameter keys. Whatever rex's model-side interface has, this has.
    _PLAN_OPS = {
        "move_to": ("target", "gripper"),
        "nudge": ("dxyz", "gripper"),
        "lift": ("dz", "gripper"),
        "rotate": ("drot", "gripper"),
        "gripper": ("state",),
        # Delegate a short action sequence to the policy after positioning.
        "policy": ("chunks", "hold"),
        # Return to the takeover pose and aperture without rewinding simulation time.
        "retreat": ("to",),
        # depth-camera grasp aimer (see ``aim``)
        "aim": ("hint", "z", "hover"),
    }
    # Stop after these ops to let the model take a look. lift is the standard verification ("lift and see whether it
    # follows"); whether to stop after a close is covered by the hard closed_empty signal, avoiding an extra round trip.
    _PLAN_CHECKPOINT_OPS = ("lift", "policy", "retreat")
    # Max chunks the policy may run per policy step. Too many turns it into "the judge reruns the whole episode",
    # which is a different trajectory rather than a repair, and cannot be attributed.
    _PLAN_POLICY_MAX_CHUNKS = int(os.environ.get("PLAN_POLICY_MAX_CHUNKS", "2"))
    # Limit the policy chunks spent within a single intervention.
    _PLAN_POLICY_MAX_TOTAL = int(os.environ.get("PLAN_POLICY_MAX_TOTAL", "4"))
    # Stop the segment if servo displacement exceeds both its relative and absolute limits.
    _OVERSHOOT_FACTOR = float(os.environ.get("PLAN_OVERSHOOT_FACTOR", "3.0"))
    _OVERSHOOT_MIN_CM = float(os.environ.get("PLAN_OVERSHOOT_MIN_CM", "10.0"))

    def reset_step_counter(self) -> dict[str, Any]:
        """Zero the measurement counter while preserving the current episode and simulator
        state.
        """
        self._require_env()
        previous = int(self._step_count)
        self._step_count = 0
        return {"step_count": 0, "previous_step_count": previous}

    # policy
    def call_cosmos(self, num_chunks: int = 2) -> dict[str, Any]:
        """Run best-of-K Cosmos chunks from the current state. The caller sets the chunk
        count, while the service owns the prompt and seed schedule.
        """
        from robouse_rsi.integrations.benchmarks.observations.robocasa import _gripper_aperture

        env = self._require_env()
        if not self._allow_cosmos:
            raise RuntimeError(
                "cosmos is disabled during this intervention window: fix the state with "
                "atomic actions (nudge/move-to/lift/gripper) and finish your turn; the "
                "harness hands control back to the policy afterwards."
            )
        self._spend_action("call_cosmos")
        # NOT gated on self._restored: that is set only by restore_snapshot, so
        # asserting on it made call_cosmos unusable from the make_failure path
        # (which is the path we actually use). Task and origin come from whichever
        # mode produced the current state -- see _current_task/_origin_timestep.
        if self._policy_obs is None:
            raise RuntimeError("no policy observation yet: call make_failure or restore_snapshot")
        client = self._policy_client()
        config = self._cosmos_config()
        num_chunks = int(num_chunks)
        if num_chunks < 1:
            raise ValueError("num_chunks must be >= 1")
        # The prompt is the episode's own instruction, verbatim; the seeds are
        # ours. See this method's docstring for why neither is a parameter.
        prompt = self._current_instruction()
        num_candidates = self._num_candidates()
        seed = self._next_cosmos_seed_base(num_chunks * num_candidates)
        action_dim = int(env.action_dim)
        # Episode budget is measured from the anchor's own timestep, exactly as
        # the recovery rollout helpers do (origin_timestep + executed steps vs
        # TASK_MAX_STEPS[task]); the service's own counter is a separate,
        # user-resettable thing and deliberately not used for the budget.
        max_steps = int(self._task_max_steps(self._current_task()))
        committed = int(self._origin_timestep())

        def step_chunk(actions: np.ndarray) -> ChunkResult:
            nonlocal committed
            executed = 0
            succeeded = False
            for action in np.asarray(actions, dtype=np.float64):
                if committed >= max_steps:
                    break
                self._raw_step(to_environment_action(action, action_dim))
                committed += 1
                executed += 1
                if env._check_success():
                    succeeded = True
                    break
            # Real frames are ALWAYS captured: with the privileged grasp
            # predicate gone from the model side, the imagined-vs-real image pair
            # is the model's only evidence about what the policy actually did.
            frames = self._guard_frames(self._render_size, where="call_cosmos")
            assert self._policy_obs is not None
            return ChunkResult(
                observation=self._policy_obs,
                steps=executed,
                stop=succeeded or committed >= max_steps,
                frames=frames,
            )

        result = run_best_of_k_closed_loop(
            client,
            observation=self._policy_obs,
            task_description=str(prompt),
            num_chunks=int(num_chunks),
            num_candidates=int(num_candidates),
            base_seed=int(seed),
            step_chunk=step_chunk,
            # Must include an incrementing counter: in make_failure mode state_id is constant
            # (task-scripted), so calls from two different states with the same seed would produce the same
            # request_id with different payloads, and the policy service replies 409
            # "request_id was reused with a different payload" (observed).
            request_prefix=(
                f"{self._run_id}-{self._instance_nonce}-{self._state_id()}"
                f"-c{self._next_call_seq()}-s{int(seed)}"
            ),
            config=config,
        )
        # The policy just drove the arm somewhere else; the jacobian probe that
        # move_to calibrated is no longer trustworthy at the new pose.
        if self._primitives is not None:
            self._primitives.invalidate_calibration()

        assert self._policy_obs is not None
        return {
            # Proprioception only. is_grasped / task_success are NOT returned --
            # see the docstring; the harness reads them via harness_oracle_grasp.
            "gripper_width": float(_gripper_aperture(self._policy_obs)),
            "imagined_frames": result["imagined_frames"],
            "real_frames": result["real_frames"],
            "value": result["value"],
            "values": result["values"],
            "selected_index": result["selected_index"],
            "seeds": result["seeds"],
            "chunks": result["chunks"],
            "steps": result["steps"],
            "committed_timestep": committed,
            "max_steps": int(max_steps),
            "step_count": int(self._step_count),
        }

    # The harness owns episode setup, privileged assessment and continuation. Expose only
    # intervention actions to the model.

    def _policy_client(self) -> Any:
        from robouse_rsi.integrations.transport.inference.client import CosmosPolicyClient

        endpoint = self._policy_endpoint
        if not endpoint:
            raise ValueError("no policy endpoint: launch with --policy-endpoint")
        return CosmosPolicyClient(endpoint)

    def _policy_clock(self) -> dict[str, Any]:
        """Policy step clock: this episode's limit, used and remaining. All None when no state is loaded."""
        try:
            episode_state = getattr(self, "_episode", None)
            if episode_state:
                # Use the episode clock shared with harness_advance.
                task = str(episode_state["task"])
                step_limit = int(episode_state.get("max_steps") or self._task_max_steps(task))
                steps_used = int(episode_state["failure_committed_timestep"])
            else:
                step_limit = int(self._task_max_steps(self._current_task()))
                steps_used = int(self._origin_timestep())
            return {
                "policy_steps_max": step_limit,
                "policy_steps_used": steps_used,
                "policy_steps_left": max(0, step_limit - steps_used),
            }
        except Exception:
            return {"policy_steps_max": None, "policy_steps_used": None, "policy_steps_left": None}

    def _task_max_steps(self, task: str) -> int:
        # STEP_TOTAL: one flat per-episode cap for every task, overriding the scale, so the strict mode
        # runs on the same 3000-step budget as the GPT Harness-VLA run. Unset/0 = the scaled cap, as before.
        total = int(os.environ.get("STEP_TOTAL", "0") or 0)
        if total > 0:
            return total
        return self._task_scaled_max_steps(task)

    def _task_scaled_max_steps(self, task: str) -> int:
        return int(round(int(TASK_MAX_STEPS[task]) * self._step_budget_scale))

    def _num_candidates(self) -> int:
        from robouse_rsi.evaluation.recovery import failure as ff

        return int(ff.POLICY_FAMILY_NUM_CANDIDATES[self._policy_family])

    def _cosmos_config(self) -> cosmos_call.CosmosCallConfig:
        from robouse_rsi.evaluation.recovery import failure as ff

        return cosmos_call.CosmosCallConfig(
            chunk_size=int(self._cfg.chunk_size),
            num_open_loop_steps=int(self._cfg.num_open_loop_steps),
            num_denoising_steps_action=int(self._cfg.num_denoising_steps_action),
            action_dim=int(ff.POLICY_FAMILY_ACTION_DIM[self._policy_family]),
        )

    def _seed_schedule_cfg(self, episode_index: int) -> Any:
        """Extend the configuration's trial range to include episode_index for environment
        construction and deterministic policy seeds.
        """

        return replace(
            self._cfg,
            num_trials_per_task=max(int(self._cfg.num_trials_per_task), int(episode_index) + 1),
        )

    @staticmethod
    def _new_expectation(
        *,
        request_id: str,
        query_index: int,
        origin_timestep: int,
        policy_seed: int,
        selected_seed: int,
        horizon: int,
        t0: Mapping[str, Any],
        plan_hash: str,
        first16_hash: str,
    ) -> Any:
        """Build the evidence tracker used by the recovery branch runner's oracle predicates."""
        from robouse_rsi.evaluation.runners.branching import PendingExpectation

        def number(value: Any) -> float | None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            return float(value)

        return PendingExpectation(
            policy_request_id=str(request_id),
            query_index=int(query_index),
            origin_timestep=int(origin_timestep),
            policy_seed=int(policy_seed),
            selected_seed=int(selected_seed),
            execution_horizon=int(horizon),
            mode="normal",
            anchor_id=None,
            retry_ordinal=None,
            task_state_t0=dict(t0),
            task_state_t8=None,
            planned_action_sha256=str(plan_hash),
            planned_first16_sha256=str(first16_hash),
            min_target_object_eef_distance=number(t0.get("target_object_eef_distance")),
            min_control_eef_distance=number(t0.get("control_eef_distance")),
            control_contact_seen=t0.get("control_contact") is True,
            eef_position_t0=list(t0["eef_position"]),
            max_eef_displacement=0.0,
            min_gripper_aperture=float(t0["gripper_aperture"]),
            max_gripper_aperture=float(t0["gripper_aperture"]),
            executed_actions=[],
        )

    @staticmethod
    def _update_expectation(
        tracker: Any, privileged: Mapping[str, Any], relative_step: int
    ) -> None:
        """Port of ``execute_plan``'s ``update_tracker``, unchanged in substance."""
        distance = privileged.get("target_object_eef_distance")
        if isinstance(distance, (int, float)) and not isinstance(distance, bool):
            tracker.min_target_object_eef_distance = (
                float(distance)
                if tracker.min_target_object_eef_distance is None
                else min(tracker.min_target_object_eef_distance, float(distance))
            )
        aperture = float(privileged["gripper_aperture"])
        tracker.min_gripper_aperture = min(tracker.min_gripper_aperture, aperture)
        tracker.max_gripper_aperture = max(tracker.max_gripper_aperture, aperture)
        control_distance = privileged.get("control_eef_distance")
        if isinstance(control_distance, (int, float)) and not isinstance(control_distance, bool):
            tracker.min_control_eef_distance = (
                float(control_distance)
                if tracker.min_control_eef_distance is None
                else min(tracker.min_control_eef_distance, float(control_distance))
            )
        tracker.control_contact_seen = (
            tracker.control_contact_seen or privileged.get("control_contact") is True
        )
        eef = np.asarray(privileged["eef_position"], dtype=np.float64)
        tracker.max_eef_displacement = max(
            tracker.max_eef_displacement,
            float(np.linalg.norm(eef - np.asarray(tracker.eef_position_t0, dtype=np.float64))),
        )
        if relative_step == 8:
            tracker.task_state_t8 = dict(privileged)

    def harness_quit(self) -> dict[str, Any]:
        """Schedule process exit after the harness receives its RPC reply."""

        threading.Timer(0.5, lambda: os._exit(0)).start()
        return {"ok": True, "pid": os.getpid()}

    def harness_release_env(self) -> dict[str, Any]:
        """Release the current environment so the harness can build the next episode in this
        process.
        """
        self._release_env()
        return {"ok": True}

    def _release_env(self) -> None:
        """Drop the environment after a failure search that did not trigger so the next seed
        can start cleanly.
        """
        self.close()
        self._cfg = None
        self._env_key = None
        self._primitives = None
        self._raw_obs = None
        self._policy_obs = None
        self._failure = None
        self._restored = None
        self._anchor = None
        self._episode = None
        self._failure_origin_timestep = 0
        self._step_count = 0

    def _build_fresh_env(
        self, task: str, seed: int, episode_index: int, obj_instance_split: str
    ) -> None:
        from robouse_rsi.evaluation.recovery import failure

        self._env, self._cfg = failure.build_fresh_env(
            task,
            seed=int(seed),
            episode_index=int(episode_index),
            obj_instance_split=str(obj_instance_split),
            run_id=self._run_id,
            output_dir=self._output_dir,
            policy_family=self._policy_family,
        )
        # Free the construction-time GL context before rendering through this service.
        render_guard.reap_leaked_contexts(self._env)
        self._env_key = (str(task), int(seed), int(episode_index), str(obj_instance_split))
        self._primitives = RecoveryPrimitives(
            _DirectEnvHandle(self), action_dim=int(self._env.action_dim)
        )

    def run_episode_to_failure(
        self,
        task: str,
        seed: int = 901,
        episode_index: int = 0,
        max_chunks: int | None = None,
        obj_instance_split: str = "B",
        record_dir: str | None = None,
        stop_on_trigger: bool = True,
    ) -> dict[str, Any]:
        """Run the policy from reset until the grasp-failure evaluator triggers. When
        recording is enabled, save predicted and observed frames for each chunk.
        """

        from robouse_rsi.evaluation.recovery import failure as ff
        from robouse_rsi.evaluation.runners.branching import (
            _array_sha256,
            _attempt_evidence,
            _privileged_snapshot,
            deterministic_policy_seed,
        )
        from robouse_rsi.evaluation.runners.oracle import evaluate_initial_failure

        if self._env is not None:
            raise RuntimeError(
                "this process already holds an env; run_episode_to_failure builds a "
                "fresh one. Start another env_service on the next port, or discard "
                "the current episode first."
            )
        if task not in TASK_MAX_STEPS:
            raise ValueError(f"unsupported official RoboCasa task: {task!r}")
        client = self._policy_client()  # fail fast, before minutes of env build

        self._build_fresh_env(task, seed, episode_index, obj_instance_split)
        env = self._env
        # Empty actions until the scene settles -- the same thing the collectors
        # do at the top of every episode. stabilize() steps the env directly, so
        # re-read the service's caches afterwards.
        ff.stabilize(env, self._cfg)
        self._refresh_observation()
        self._step_count = 0

        instruction = str(env.get_ep_meta().get("lang") or "")
        config = self._cosmos_config()
        horizon = int(config.num_open_loop_steps)
        # Apply the configured step-budget scale to the harness episode.
        max_steps = int(self._task_max_steps(task))
        total_chunks = int(math.ceil(max_steps / horizon))
        chunk_budget = total_chunks if max_chunks is None else min(int(max_chunks), total_chunks)
        seed_cfg = self._seed_schedule_cfg(int(episode_index))
        action_dim = int(env.action_dim)

        def _flush_record(final_reason: str, task_success: bool) -> str | None:
            """Write this episode's frames and labels to disk. Instrumentation failures must never affect the main flow."""
            if not record_dir or not rec:
                return None
            try:
                d = Path(record_dir)
                d.mkdir(parents=True, exist_ok=True)
                stem = f"{task}_s{int(seed)}_ep{int(episode_index)}"
                np.savez_compressed(d / f"{stem}.npz", **rec)
                (d / f"{stem}.json").write_text(
                    json.dumps(
                        {
                            "task": task,
                            "seed": int(seed),
                            "episode_index": int(episode_index),
                            "instruction": instruction,
                            "reason": final_reason,
                            "task_success": bool(task_success),
                            "chunks": rec_meta,
                        },
                        ensure_ascii=False,
                        indent=1,
                    )
                )
                return str(d / f"{stem}.npz")
            except Exception:
                return None

        rec: dict[str, Any] = {}
        rec_meta: list[dict[str, Any]] = []
        pending_e: list[
            tuple[int, str]
        ] = []  # waits for the next chunk's t16 to serve as its t32_E
        REC_CAMS = ("primary_image", "wrist_image")

        def _obs_frames() -> dict[str, Any]:
            o = self._policy_obs or {}
            return {c: np.asarray(o[c]).copy() for c in REC_CAMS if c in o}

        committed = 0
        reason = "chunk_budget_exhausted"
        for chunk_index in range(chunk_budget):
            if committed >= max_steps:
                reason = "step_budget_exhausted"
                break
            assert self._policy_obs is not None
            observation = dict(self._policy_obs)
            t0 = _privileged_snapshot(env, task, observation)
            policy_seed = int(
                deterministic_policy_seed(
                    seed_cfg,
                    episode_idx=int(episode_index),
                    query_index=int(chunk_index),
                    retry=False,
                )
            )
            request_id = (
                f"{self._run_id}-{self._instance_nonce}-ep{int(episode_index):03d}-t{committed:04d}"
                f"-q{chunk_index:04d}-c{self._next_call_seq()}"
            )
            batch = cosmos_call.request_candidates(
                client,
                observation,
                instruction,
                base_seed=policy_seed,
                # The episode itself is the OFFICIAL single-query loop, not
                # best-of-K: the failure we hand the explorer has to be one the
                # deployed baseline would really have produced.
                num_candidates=1,
                request_id=request_id,
                config=config,
                return_future_images=bool(record_dir),
            )
            plan = np.asarray(batch.actions[0], dtype=np.float64)
            if record_dir:
                # request_candidates has already grouped the images by camera.
                for cam, img in (batch.future_images or {}).items():
                    arr = np.asarray(img, dtype=np.uint8)
                    if arr.ndim == 4:  # (candidate, H, W, 3): K=1 in this loop
                        arr = arr[0]
                    rec[f"c{chunk_index:03d}_imagined_{cam}"] = arr
            first16 = np.asarray(plan[:horizon], dtype=np.float64)
            limit = min(horizon, max_steps - committed)
            tracker = self._new_expectation(
                request_id=request_id,
                query_index=chunk_index,
                origin_timestep=committed,
                policy_seed=policy_seed,
                selected_seed=int(batch.seeds[0]),
                horizon=limit,
                t0=t0,
                plan_hash=_array_sha256(plan),
                first16_hash=_array_sha256(first16),
            )
            privileged: dict[str, Any] = dict(t0)
            succeeded = False
            for index in range(limit):
                action = np.asarray(first16[index], dtype=np.float64)
                tracker.executed_actions.append(np.array(action, copy=True))
                self._raw_step(to_environment_action(action, action_dim))
                committed += 1
                assert self._policy_obs is not None
                privileged = _privileged_snapshot(env, task, self._policy_obs)
                self._update_expectation(tracker, privileged, index + 1)
                if privileged["task_success"]:
                    succeeded = True
                    break
            if record_dir:
                # This chunk's t16 (also serves as the previous chunk's t32_E)
                f16 = _obs_frames()
                for cam, img in f16.items():
                    rec[f"c{chunk_index:03d}_actual16_{cam}"] = img
                for prev_idx, _ in pending_e:
                    for cam, img in f16.items():
                        rec[f"c{prev_idx:03d}_actual32E_{cam}"] = img
                pending_e = [(chunk_index, "waiting")]

                # A: snapshot -> dry-run the remaining 16 steps of the same plan -> grab frames -> roll back
                # This continuation is "diagnostic only", consistent with the recovery branching convention:
                # no policy re-query, rolled back afterwards, control protocol unaffected.
                tail = np.asarray(plan[horizon : horizon + horizon], dtype=np.float64)
                if not succeeded and len(tail) > 0:
                    try:
                        mark = ff.capture(
                            env,
                            self._cfg,
                            task=task,
                            instruction=instruction,
                            object_name=None,
                            mode="t32A_mark",
                            detail={},
                        )
                        for a in tail:
                            self._raw_step(
                                to_environment_action(np.asarray(a, dtype=np.float64), action_dim)
                            )
                        for cam, img in _obs_frames().items():
                            rec[f"c{chunk_index:03d}_actual32A_{cam}"] = img
                        ff.restore(env, self._cfg, mark)
                        self._refresh_observation()
                        if self._primitives is not None:
                            self._primitives.invalidate_calibration()
                    except Exception as exc:  # instrumentation must never affect the main flow
                        rec_meta.append({"chunk": chunk_index, "t32A_error": repr(exc)[:200]})

            if succeeded:
                reason = "task_success"
                break
            if limit < horizon or tracker.task_state_t8 is None:
                # A censored chunk has no t16 (and maybe no t8) to judge; the
                # collectors skip the oracle call in exactly this case rather
                # than feeding it a short window.
                reason = "censored_chunk_at_step_budget"
                break
            evidence = _attempt_evidence(tracker)
            decision = evaluate_initial_failure(
                task,
                t0,
                tracker.task_state_t8,
                privileged,
                attempt_evidence=evidence,
                task_description=instruction,
            )
            if record_dir:
                rec_meta.append(
                    {
                        "chunk": int(chunk_index),
                        "committed": int(committed),
                        "eligible_failure": bool(decision["eligible_failure"]),
                        "reason": decision.get("reason"),
                        "is_grasped": bool(
                            privileged.get("grasped_objects")
                            and "obj" in set(privileged["grasped_objects"])
                        ),
                        "task_success": bool(privileged.get("task_success")),
                    }
                )
            if not decision["eligible_failure"]:
                continue
            if record_dir and not stop_on_trigger:
                # Dataset mode: record the trigger point but keep running the full episode to get episode-level labels
                rec_meta[-1]["first_trigger"] = True
                continue

            state = ff.capture(
                env,
                self._cfg,
                task=task,
                instruction=instruction,
                object_name=ff.object_display_name(env),
                mode="policy",
                detail={
                    "chunk_index": int(chunk_index),
                    "committed_timestep": int(committed),
                    "policy_seed": policy_seed,
                    "policy_request_id": request_id,
                    "decision": decision,
                    "attempt_evidence": evidence,
                },
            )
            self._failure = state
            self._failure_origin_timestep = int(committed)
            self._episode = {
                "task": str(task),
                "seed": int(seed),
                "episode_index": int(episode_index),
                "obj_instance_split": str(obj_instance_split),
                "instruction": instruction,
                "failure_committed_timestep": int(committed),
                "next_query_index": int(chunk_index) + 1,
                "max_steps": max_steps,
                "total_chunks": total_chunks,
            }
            self._refresh_observation()
            self._step_count = 0
            self._primitives.invalidate_calibration()
            return {
                "record_npz": _flush_record("eligible_failure", False),
                "triggered": True,
                "chunk_index": int(chunk_index),
                "committed_timestep": int(committed),
                "instruction": instruction,
                "task": str(task),
                "seed": int(seed),
                "episode_index": int(episode_index),
                "object_name": state.object_name,
                "decision": decision,
                "attempt_evidence": evidence,
                "step_count": int(self._step_count),
            }

        task_success = bool(env._check_success())
        # Nothing usable came out of this episode. Free the env so the caller can
        # immediately try another seed in this same process.
        _rec_path = _flush_record(reason, reason == "task_success")
        self._release_env()
        return {
            "record_npz": _rec_path,
            "triggered": False,
            "reason": "task_success" if task_success else reason,
            "task_success": task_success,
            "committed_timestep": int(committed),
            "task": str(task),
            "seed": int(seed),
            "episode_index": int(episode_index),
        }

    #  Full-episode VLM supervision experiment (judge): start from t=0, hand to the judge every N chunks

    def harness_episode_begin(
        self,
        task: str,
        seed: int = 901,
        episode_index: int = 0,
        obj_instance_split: str = "B",
        max_steps_extra: int = 0,
    ) -> dict[str, Any]:
        """Build and settle the scene at timestep zero, ready for the harness to advance the
        policy.
        """

        from robouse_rsi.evaluation.recovery import failure as ff

        if self._env is not None:
            raise RuntimeError(
                "this process already holds an env; start another env_service "
                "on the next port, or discard the current episode first."
            )
        if task not in TASK_MAX_STEPS:
            raise ValueError(f"unsupported official RoboCasa task: {task!r}")
        self._policy_client()  # fail fast, rather than finding the policy service down after building the env

        self._build_fresh_env(task, seed, episode_index, obj_instance_split)
        ff.stabilize(self._env, self._cfg)
        self._refresh_observation()
        self._guard_observation("episode_begin")
        self._step_count = 0

        instruction = str(self._env.get_ep_meta().get("lang") or "")
        horizon = int(self._cosmos_config().num_open_loop_steps)
        # ``max_steps_extra`` adds a few steps beyond the task's step limit (default 0). Every step in a judge window is
        # counted on the episode clock (_raw_step / _charge_clock), so the treatment arm gets no free sim steps and the
        # control arm needs no compensation.
        max_steps = self._task_max_steps(task) + max(0, int(max_steps_extra))
        self._episode = {
            "task": str(task),
            "seed": int(seed),
            "episode_index": int(episode_index),
            "obj_instance_split": str(obj_instance_split),
            "instruction": instruction,
            "failure_committed_timestep": 0,
            "next_query_index": 0,
            "max_steps": max_steps,
            "total_chunks": int(math.ceil(max_steps / horizon)),
        }
        self._failure_origin_timestep = 0
        self._act_log = []
        self._pose_hist = []
        self._pre_grasp_pose = None
        self._grasp_events = []
        self._waypoints = []
        self._window_snapshot = None
        self._charge_clock = False
        self._resets_used = 0
        self._resets_this_window = 0
        self._collateral_log = []
        return {
            "ok": True,
            "task": task,
            "seed": int(seed),
            "episode_index": int(episode_index),
            "instruction": instruction,
            "horizon": horizon,
            "max_steps": max_steps,
            "total_chunks": self._episode["total_chunks"],
            "policy_family": self._policy_family,
            "scaled_max_steps": self._task_scaled_max_steps(task),
        }

    def harness_advance(
        self,
        num_chunks: int = 1,
        frame_size: int = 256,
        frame_cameras: Sequence[str] = ("primary", "secondary", "wrist"),
    ) -> dict[str, Any]:
        """Advance the policy and its deterministic query cursor, saving a review frame per
        chunk. Harness advances consume episode steps independently of the model's action
        budget.
        """
        from robouse_rsi.evaluation.runners.branching import deterministic_policy_seed
        from robouse_rsi.integrations.benchmarks.control.robocasa import (
            BASE_MODE_INDEX,
            GRIPPER_INDEX,
            OSC_POS_SCALE,
            OSC_ROT_SCALE,
        )
        from robouse_rsi.integrations.benchmarks.observations.robocasa import _gripper_aperture

        if self._episode is None:
            raise RuntimeError("no episode: call harness_episode_begin first")
        env = self._require_env()
        assert self._policy_obs is not None
        episode = self._episode
        task = str(episode["task"])
        episode_index = int(episode["episode_index"])
        instruction = str(episode["instruction"])
        budget = int(episode.get("max_steps") or self._task_max_steps(task))
        client = self._policy_client()
        config = self._cosmos_config()
        horizon = int(config.num_open_loop_steps)
        seed_cfg = self._seed_schedule_cfg(episode_index)
        action_dim = int(env.action_dim)
        num_candidates = self._num_candidates()

        committed = int(episode["failure_committed_timestep"])
        query_index = int(episode["next_query_index"])
        succeeded = bool(env._check_success())
        frames: list[dict[str, Any]] = []
        frame_steps: list[int] = []
        executed = 0
        stopped = "chunks_done"

        def _grip_xyz() -> np.ndarray:
            # Use proprioceptive robot0_eef_pos, not sim.data.site_xpos: the latter is internal simulator
            # state that a real robot lacks. Must copy -- the observation array is overwritten by the next step, and keeping it as
            # "position at chunk start" would yield a displacement that is always 0.
            return np.array(self._obs_value("robot0_eef_pos"), dtype=np.float64)

        def _width() -> float:
            return float(_gripper_aperture(self._policy_obs))

        def _eef_quat() -> np.ndarray:
            return np.array(self._obs_value("robot0_eef_quat"), dtype=np.float64)

        def _eef_rpy_deg() -> list | None:
            # robosuite quaternions are (x, y, z, w); report roll/pitch/yaw in degrees so the judge can
            # read the wrist pose it would change with a rotate step. Telemetry only: never let it
            # break harness_advance (the control arm runs through here too).
            try:
                x, y, z, w = [float(v) for v in _eef_quat()]
            except Exception:
                return None
            roll = np.degrees(np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
            pitch = np.degrees(np.arcsin(np.clip(2 * (w * y - z * x), -1.0, 1.0)))
            yaw = np.degrees(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
            return [round(float(roll), 1), round(float(pitch), 1), round(float(yaw), 1)]

        def _joint_pos() -> list | None:
            try:
                return [
                    round(float(v), 3)
                    for v in np.asarray(self._obs_value("robot0_joint_pos")).reshape(-1)
                ]
            except Exception:
                return None

        # Gripper state machine: only the one decidable state, "fully closed with nothing between the fingers", logging entry and exit.
        # Aperture cannot distinguish holding from open: an object can prop the fingers apart.
        # It records the start of each empty grasp: the step and the end-effector position. That is where "this one missed".
        empty_w = _grip_empty_w_for(task)
        empty_now = _width() < empty_w

        for _ in range(int(num_chunks)):
            if succeeded:
                stopped = "task_success"
                break
            if committed >= budget:
                stopped = "step_budget_exhausted"
                break
            if query_index >= int(episode["total_chunks"]) * 4:
                stopped = "seed_schedule_exhausted"
                break
            policy_seed = int(
                deterministic_policy_seed(
                    seed_cfg, episode_idx=episode_index, query_index=query_index, retry=False
                )
            )
            request_id = (
                f"{self._run_id}-{self._instance_nonce}-ep{episode_index:03d}-adv"
                f"-t{committed:04d}-q{query_index:04d}-c{self._next_call_seq()}"
            )
            batch = cosmos_call.request_candidates(
                client,
                dict(self._policy_obs),
                instruction,
                base_seed=policy_seed,
                num_candidates=num_candidates,
                request_id=request_id,
                config=config,
                return_future_images=False,
            )
            values = np.asarray(batch.values, dtype=np.float64)
            pick = int(np.argmax(values)) if values.size else 0
            plan = np.asarray(batch.actions[pick], dtype=np.float64)
            limit = min(horizon, budget - committed)
            midpoint = limit // 2
            action_segment = np.asarray(plan[:limit], dtype=np.float64)
            chunk_t0 = int(committed)
            chunk_eef0 = _grip_xyz()
            try:
                self._pose_hist.append(
                    {
                        "t": chunk_t0,
                        "eef": [round(float(v), 4) for v in chunk_eef0],
                        "quat": [float(v) for v in np.asarray(self._obs_value("robot0_eef_quat"))],
                        "width_m": float(_width()),
                    }
                )
                if len(self._pose_hist) > 400:
                    del self._pose_hist[:-400]
            except Exception:
                pass
            for index in range(limit):
                self._raw_step(
                    to_environment_action(np.asarray(plan[index], dtype=np.float64), action_dim)
                )
                committed += 1
                executed += 1
                gripper_width = _width()
                if not empty_now and gripper_width < empty_w:
                    empty_now = True
                    self._grasp_events.append(
                        {
                            "index": len(self._grasp_events),
                            "t": int(committed),
                            "eef": [round(float(v), 4) for v in _grip_xyz()],
                            "width_mm": round(gripper_width * 1000.0, 1),
                            "event": "closed-empty",
                        }
                    )
                    # Approach pose before the empty grasp: start of the chunk preceding the one where it closed empty, with the gripper open then.
                    try:
                        approach_poses = [
                            pose
                            for pose in self._pose_hist
                            if pose["t"] <= int(committed) - 16 and pose["width_m"] > 0.03
                        ]
                        if not approach_poses:
                            approach_poses = [
                                pose for pose in self._pose_hist if pose["width_m"] > 0.03
                            ]
                        if approach_poses:
                            approach_pose = approach_poses[-1]
                            self._pre_grasp_pose = {
                                "t": int(approach_pose["t"]),
                                "eef": list(approach_pose["eef"]),
                                "quat": list(approach_pose["quat"]),
                                "width_mm": round(approach_pose["width_m"] * 1000.0, 1),
                                "miss_t": int(committed),
                            }
                    except Exception:
                        pass
                elif empty_now and gripper_width > GRIP_NOTEMPTY_W:
                    empty_now = False
                    self._grasp_events.append(
                        {
                            "index": len(self._grasp_events),
                            "t": int(committed),
                            "eef": [round(float(v), 4) for v in _grip_xyz()],
                            "width_mm": round(gripper_width * 1000.0, 1),
                            "event": "reopened",
                        }
                    )
                # Also sample one frame inside the chunk: human review found "the drop happens inside the chunk and is only visible in the next frame";
                # sampling only at chunk end collapses the whole chunk into one static image.
                if index == midpoint - 1 and midpoint > 0:
                    shot = self._guard_frames(frame_size, where="advance_mid")
                    frames.append(
                        {k: np.ascontiguousarray(shot[k]) for k in frame_cameras if k in shot}
                    )
                    frame_steps.append(int(committed))
                if env._check_success():
                    succeeded = True
                    break
            query_index += 1
            shot = self._guard_frames(frame_size, where="advance_end")
            frames.append({k: np.ascontiguousarray(shot[k]) for k in frame_cameras if k in shot})
            frame_steps.append(int(committed))
            # What this chunk's policy commanded, where the end effector actually went, and how wide the gripper is.
            # Commands are in action units, scaled by the OSC scale into meters/radians so the judge need not convert.
            eef1 = _grip_xyz()
            self._act_log.append(
                {
                    "chunk": int(query_index - 1),
                    "t": [chunk_t0, int(committed)],
                    "cmd_dpos_cm": [
                        round(float(v) * OSC_POS_SCALE * 100.0, 1)
                        for v in action_segment[:, 0:3].sum(axis=0)
                    ],
                    "cmd_drot_rad": [
                        round(float(v) * OSC_ROT_SCALE, 2)
                        for v in action_segment[:, 3:6].sum(axis=0)
                    ],
                    "cmd_gripper": round(float(action_segment[:, GRIPPER_INDEX].mean()), 2),
                    # Last 5 dims: accumulated base commands [forward/back, left/right, turn, lift] + mode (fraction of steps driving the base, >0)
                    "cmd_base": (
                        [
                            round(float(v), 2)
                            for v in action_segment[:, GRIPPER_INDEX + 1 : BASE_MODE_INDEX].sum(
                                axis=0
                            )
                        ]
                        if action_segment.shape[1] > BASE_MODE_INDEX
                        else None
                    ),
                    "base_mode_frac": (
                        round(float((action_segment[:, BASE_MODE_INDEX] > 0).mean()), 2)
                        if action_segment.shape[1] > BASE_MODE_INDEX
                        else None
                    ),
                    "eef_to": [round(float(v), 4) for v in eef1],
                    # wrist orientation at the end of the chunk (proprioception, degrees)
                    "eef_rpy_deg": _eef_rpy_deg(),
                    "moved_cm": round(float(np.linalg.norm(eef1 - chunk_eef0)) * 100.0, 1),
                    "width_mm": round(_width() * 1000.0, 1),
                }
            )
            self._waypoints.append({"t": int(committed), "xyz": [round(float(v), 4) for v in eef1]})

        episode["failure_committed_timestep"] = int(committed)
        episode["next_query_index"] = int(query_index)
        self._failure_origin_timestep = int(committed)
        # Ground truth: object world coordinates + whether it is grasped. The harness side uses it to mark objects on the replay page,
        # so human reviewers need not search the image by eye. The judge never gets these fields (it receives only the overview image).
        try:
            from robouse_rsi.evaluation.recovery import anchors as _sb
            from robouse_rsi.integrations.benchmarks.observations.robocasa import (
                _grasped_object_names as _gon,
            )

            truth = {
                "object_xyz": [float(v) for v in _sb.target_object_xyz(env)],
                "is_grasped": bool("obj" in set(_gon(env))),
            }
        except Exception as exc:
            truth = {"error": repr(exc)[:120]}
        if self._primitives is not None:
            self._primitives.invalidate_calibration()
        return {
            "task_success": bool(succeeded or env._check_success()),
            "committed_timestep": int(committed),
            # This episode's policy step limit. harness.py uses it to write "used X / limit Y" in telemetry.
            "max_steps": int(budget),
            "next_query_index": int(query_index),
            "steps_executed": int(executed),
            "chunks_done": len(frames),
            "stopped": stopped,
            "truth": truth,
            # Proprioceptive history, visible to the judge (unlike truth, which is only for post-hoc harness checks).
            "telemetry": {
                # whole episode (a 900-step episode is ~60 chunks); harness.py shows the last TEL_CHUNKS
                # as a table and samples the earlier ones into a trajectory summary.
                "chunks": self._act_log[-120:],
                "grasp_attempts": self._grasp_events,
                "pre_grasp_pose": (dict(self._pre_grasp_pose) if self._pre_grasp_pose else None),
                "eef_now": [round(float(v), 4) for v in _grip_xyz()],
                "eef_quat_now": (
                    [round(float(v), 4) for v in _eef_quat()]
                    if _eef_rpy_deg() is not None
                    else None
                ),
                "eef_rpy_now_deg": _eef_rpy_deg(),
                "joint_pos_now": _joint_pos(),
                "width_mm": round(_width() * 1000.0, 1),
            },
            "done": bool(succeeded or committed >= budget or stopped != "chunks_done"),
            # render-guard counters for this process (benchmark/render_guard.py); all zero on a clean episode
            "render_guard": render_guard.counters(),
            "frames": frames,
            "frame_steps": frame_steps,
        }

    def resume_episode(
        self,
        max_steps: int | None = None,
        record_frames: bool = False,
        frame_size: int = 256,
        frame_cameras: Sequence[str] = ("primary", "secondary", "wrist"),
    ) -> dict[str, Any]:
        """Continue this episode from the current simulator state and query schedule to obtain
        its final verdict.
        """
        from robouse_rsi.evaluation.runners.branching import deterministic_policy_seed

        if self._episode is None:
            raise RuntimeError(
                "no episode to resume: resume_episode continues an episode started "
                "by run_episode_to_failure (a scripted make_failure has no episode)"
            )
        env = self._require_env()
        assert self._policy_obs is not None
        episode = self._episode
        task = str(episode["task"])
        episode_index = int(episode["episode_index"])
        instruction = str(episode["instruction"])
        budget = (
            int(max_steps)
            if max_steps is not None
            else int(episode.get("max_steps") or self._task_max_steps(task))
        )
        client = self._policy_client()
        config = self._cosmos_config()
        horizon = int(config.num_open_loop_steps)
        seed_cfg = self._seed_schedule_cfg(episode_index)
        action_dim = int(env.action_dim)

        committed = int(self._origin_timestep())
        query_index = int(episode["next_query_index"])
        executed_total = 0
        succeeded = bool(env._check_success())
        # rounds experiment: save a low-resolution frame after each chunk; the harness stitches them into a keyframe image for the model,
        # so it sees "what actually happened after handing back to the policy" (outcomes like lifted-then-dropped that local predicates miss).
        frames: list[dict[str, Any]] = []
        frame_steps: list[int] = []
        eef_track: list[list[float]] = []

        def _track() -> None:
            try:
                eef_track.append(
                    [
                        round(float(v), 5)
                        for v in np.asarray(
                            env.sim.data.site_xpos[
                                env.sim.model.site_name2id("gripper0_right_grip_site")
                            ],
                            dtype=np.float64,
                        )
                    ]
                )
            except Exception:
                try:
                    eef_track.append(
                        [
                            round(float(v), 5)
                            for v in np.asarray(self._obs_value("robot0_eef_pos"), dtype=np.float64)
                        ]
                    )
                except Exception:
                    pass

        def _snap() -> None:
            if not record_frames:
                return
            shot = self._guard_frames(frame_size, where="resume")
            frames.append({k: np.ascontiguousarray(shot[k]) for k in frame_cameras if k in shot})
            frame_steps.append(int(committed))

        _snap()
        _track()
        while not succeeded and committed < budget:
            assert self._policy_obs is not None
            policy_seed = int(
                deterministic_policy_seed(
                    seed_cfg,
                    episode_idx=episode_index,
                    query_index=query_index,
                    retry=False,
                )
            )
            # The call sequence number is NOT decoration: a paired trial resumes
            # twice from the same (episode, timestep, query_index), and the
            # generation server answers a reused request_id carrying a different
            # payload with 409 "request_id was reused with a different payload".
            request_id = (
                f"{self._run_id}-{self._instance_nonce}-ep{episode_index:03d}-resume-t{committed:04d}"
                f"-q{query_index:04d}-c{self._next_call_seq()}"
            )
            batch = cosmos_call.request_candidates(
                client,
                dict(self._policy_obs),
                instruction,
                base_seed=policy_seed,
                num_candidates=1,
                request_id=request_id,
                config=config,
                return_future_images=False,
            )
            plan = np.asarray(batch.actions[0], dtype=np.float64)
            limit = min(horizon, budget - committed)
            for index in range(limit):
                self._raw_step(
                    to_environment_action(np.asarray(plan[index], dtype=np.float64), action_dim)
                )
                committed += 1
                executed_total += 1
                if env._check_success():
                    succeeded = True
                    break
            _snap()
            _track()
            query_index += 1
            if query_index >= int(episode["total_chunks"]) * 4:
                # deterministic_policy_seed validates query_index against the
                # schedule; stop rather than walk off the end of it.
                break
        if self._primitives is not None:
            self._primitives.invalidate_calibration()
        # Keep the query cursor at the captured failure so both arms of a paired trial
        # resume with identical policy seeds.
        out: dict[str, Any] = {
            "task_success": bool(succeeded or env._check_success()),
            "steps_executed": int(executed_total),
            "committed_timestep": int(committed),
            "task": task,
            "step_count": int(self._step_count),
        }
        if record_frames:
            out["frames"] = frames
            out["frame_steps"] = frame_steps
        if len(eef_track) >= 2:
            arr = np.asarray(eef_track, dtype=np.float64)
            seg = np.linalg.norm(np.diff(arr, axis=0), axis=1)
            tail = seg[-3:] if len(seg) >= 3 else seg
            out["eef_path_len_m"] = round(float(seg.sum()), 4)
            out["eef_move_last3_chunks_m"] = round(float(tail.sum()), 4)
            out["eef_track"] = [list(map(float, p)) for p in arr]
            # Last 3 chunks (cosmos 48 steps / pi05 75 steps) moved < 1 cm: treated as stalled;
            # more step budget is pointless here -- the policy was not cut off, it stopped moving on its own.
            out["stalled_at_end"] = bool(tail.sum() < 0.01)
        out["hit_step_budget"] = bool(committed >= budget and not succeeded)
        return out


#  Launcher


def run_from_options(args):
    if args.cuda_device is not None:
        # EGL device indices can differ from CUDA ordinals. Select MuJoCo's EGL device and
        # PyTorch's device independently to avoid robosuite's visibility check.
        previous = os.environ.get("CUDA_VISIBLE_DEVICES")
        if previous is not None:
            print(
                f"CUDA_VISIBLE_DEVICES={previous} is set; clearing it and pinning via "
                f"MUJOCO_EGL_DEVICE_ID + torch.cuda.set_device({args.cuda_device}) instead",
                file=sys.stderr,
                flush=True,
            )
            os.environ.pop("CUDA_VISIBLE_DEVICES", None)
        configure_egl_device(args.cuda_device)
        import torch

        torch.cuda.set_device(args.cuda_device)

    output_dir = Path(args.output_dir)
    log_path = Path(args.log) if args.log else output_dir / "env_service_calls.jsonl"
    port = pick_port(args.host, args.port, args.port_tries)

    service = RecoveryEnvService(
        anchors_jsonl=args.anchors_jsonl,
        output_dir=output_dir,
        run_id=args.run_id,
        log_path=log_path,
        policy_endpoint=args.policy_endpoint,
        render_size=args.render_size,
        debug_resets=args.debug_resets,
        policy_family=args.policy_family,
        step_budget_scale=args.step_budget_scale,
    )
    service.serve(transport="http", host=args.host, port=port, parent_watch=args.parent_watch)
    return 0
