# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Execute the RoboProbe joint workflow inside the owned RoboDojo simulator."""
from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from openrsi.components.agent.roboprobe.joint import JointAgentPolicy
from openrsi.components.agent.roboprobe.trace import (
    env_step,
    frame_ranges,
    measured_flange_poses,
    named_state,
    video_frame_counts,
)
from openrsi.config.roboprobe import validate_rgb_only_depth
from openrsi.core.roboprobe import CapabilityFailure, InfrastructureFailure
from openrsi.integrations.benchmarks.roboprobe.adapter import _action_spec, _observation
from openrsi.integrations.benchmarks.roboprobe.probe import probe_joint_directions
from openrsi.integrations.providers.roboprobe_codex import planner_client_from_env
from openrsi.runtime.roboprobe.evidence import (
    _live_frame_recorder,
    _model_view_images,
    _sanitize_for_transcript,
    _transcript_secrets,
    _write_probe_report,
    _write_transcript,
)
from openrsi.runtime.roboprobe.live_frames import LiveFrameRecorder


def _mark_incomplete_episode_failed(task_env: Any) -> None:
    if task_env.is_episode_end():
        return
    running = (
        task_env.get_running_env_idx_list()
        if hasattr(task_env, "get_running_env_idx_list")
        else [0]
    )
    success = getattr(task_env, "success", None)
    if success is None:
        raise RuntimeError(
            "L3 inspect policy stopped before official termination and the "
            "environment does not expose a failure state."
        )
    for env_idx in running:
        success[env_idx] = False
    task_env.is_episode_end()
    print(
        f"[L3 inspect] policy stopped early; marked envs failed: {running}",
        flush=True,
    )


def eval_one_episode(
    TASK_ENV: Any,
    model_client: Any,
    *,
    policy_factory: Callable[..., JointAgentPolicy] | None = None,
) -> None:
    del model_client  # L3 inspect serves no VLA
    env = dict(os.environ)
    trace_dir = env.get("L3_INSPECT_TRACE_DIR")
    if not trace_dir:
        print(
            "[L3 inspect] L3_INSPECT_TRACE_DIR is unset; transcript is not archived "
            "for this episode",
            flush=True,
        )
    policy: JointAgentPolicy | None = None
    policy_step = 0
    stopped = False
    termination_reason: str | None = None
    failure_kind: str | None = None
    infrastructure_error: InfrastructureFailure | None = None
    turns: list[dict[str, Any]] = []
    instruction: str | None = None
    recorder: LiveFrameRecorder | None = None

    def flush_transcript() -> None:
        """Publish the transcript mid-episode so the console can follow along.

        Without this the file appears only in the `finally` block, and a running
        job has nothing structured on disk to read. A flush that fails must not
        end an episode that is otherwise fine.
        """
        if not trace_dir:
            return
        try:
            _write_transcript(
                policy,
                TASK_ENV,
                env,
                termination_reason=None,
                failure_kind=None,
                instruction=instruction,
                turns=turns,
                in_progress=True,
            )
        except (Exception, InfrastructureFailure) as error:
            print(f"[L3 inspect] transcript flush failed: {error}", flush=True)

    try:
        validate_rgb_only_depth(env)
        step_limit_raw = str(env.get("L3_INSPECT_ENV_STEP_LIMIT", "") or "").strip()
        if step_limit_raw:
            try:
                step_limit_override = int(step_limit_raw)
            except ValueError as error:
                raise InfrastructureFailure(
                    f"L3_INSPECT_ENV_STEP_LIMIT={step_limit_raw!r} is not an int"
                ) from error
            if step_limit_override <= 0:
                raise InfrastructureFailure(
                    "L3_INSPECT_ENV_STEP_LIMIT must be a positive int"
                )
            # Probe-only: leave the task's default step_lim alone unless a
            # launch explicitly asks for a longer official budget.
            cap = getattr(TASK_ENV, "_openrsi_step_limit", step_limit_override)
            TASK_ENV.step_lim = min(step_limit_override, cap)
            print(
                f"[L3 inspect] env step_lim overridden to {TASK_ENV.step_lim}",
                flush=True,
            )
        action_spec = _action_spec(TASK_ENV)
        if env.get("L3_INSPECT_EMBODIMENT_PROBE") == "1":
            report = probe_joint_directions(TASK_ENV, delta_rad=0.05)
            report["embodiment_docs"] = action_spec.docs
            path = _write_probe_report(report, TASK_ENV, env)
            termination_reason = "embodiment_probe"
            failure_kind = "diagnostic"
            stopped = True
            print(f"[L3 inspect] embodiment probe written to {path}", flush=True)
            return
        policy = (
            JointAgentPolicy(
                action_spec=action_spec, env=env, client=planner_client_from_env(env)
            )
            if policy_factory is None
            else policy_factory(
                action_spec=action_spec,
                env=env,
                task_env=TASK_ENV,
            )
        )
        while not TASK_ENV.is_episode_end():
            observation_frame_start = video_frame_counts(TASK_ENV)
            observation = _observation(TASK_ENV, policy_step)
            observation_frame_end = video_frame_counts(TASK_ENV)
            instruction = observation.instruction
            if policy_step == 0:
                policy.prepare(observation)
                recorder = _live_frame_recorder(trace_dir, env, policy)
            if recorder is not None:
                recorder.record(_model_view_images(observation.images, env), step=policy_step)
            transcript_before = (
                len(policy.transcript())
                if hasattr(policy, "transcript") and policy.transcript() is not None
                else 0
            )
            observation_record = {
                "env_step": env_step(TASK_ENV),
                "state": named_state(action_spec.labels, observation.state),
                "flange": measured_flange_poses(observation.state),
                "cameras": frame_ranges(
                    observation_frame_start,
                    observation_frame_end,
                    include_frame=True,
                ),
            }
            try:
                chunk = policy.act(observation)
            except (Exception, InfrastructureFailure) as error:
                calls = (
                    policy.transcript()[transcript_before:]
                    if hasattr(policy, "transcript") and policy.transcript() is not None
                    else []
                )
                turns.append(
                    {
                        "policy_step": policy_step,
                        "observation": observation_record,
                        "llm_calls": calls,
                        "decision": None,
                        "execution": None,
                        "error": f"{type(error).__name__}: {error}",
                    }
                )
                raise
            policy_step += 1
            calls = (
                policy.transcript()[transcript_before:]
                if hasattr(policy, "transcript") and policy.transcript() is not None
                else []
            )
            execution_frame_start = video_frame_counts(TASK_ENV)
            env_step_start = env_step(TASK_ENV)
            played = 0
            episode_end_mid_chunk = False
            for action in chunk.actions:
                if TASK_ENV.is_episode_end():
                    episode_end_mid_chunk = played < len(chunk.actions)
                    break
                TASK_ENV.take_action(dict(action.data))
                played += 1
                # RoboDojo appends the official mp4 only inside get_obs. Flush
                # after every waypoint so interpolated motion is visible.
                executed = _observation(TASK_ENV, observation.step)
                if recorder is not None:
                    recorder.record(
                        _model_view_images(executed.images, env),
                        step=observation.step,
                    )
                if action.meta.get("request_stop"):
                    stopped = True
                    reason = action.meta.get("stop_reason")
                    termination_reason = str(reason)
                    print(
                        f"[L3 inspect] policy {reason}: {action.meta.get('stop_detail')}",
                        flush=True,
                    )
                    break
                if TASK_ENV.is_episode_end():
                    episode_end_mid_chunk = played < len(chunk.actions)
                    break
            policy.confirm_executed(played)
            execution_frame_end = video_frame_counts(TASK_ENV)
            decision = dict(chunk.meta.get("trace") or {})
            turns.append(
                {
                    "policy_step": observation.step,
                    "observation": observation_record,
                    "llm_calls": calls,
                    "decision": decision,
                    "execution": {
                        "env_step_start": env_step_start,
                        "env_step_end": env_step(TASK_ENV),
                        "planned_waypoints": int(
                            decision.get("planned_waypoints", len(chunk.actions))
                        ),
                        "executed_waypoints": played,
                        "stopped_early": played < len(chunk.actions),
                        "episode_end_mid_chunk": episode_end_mid_chunk,
                        "cameras": frame_ranges(
                            execution_frame_start,
                            execution_frame_end,
                        ),
                    },
                }
            )
            flush_transcript()
            if stopped:
                break
    except CapabilityFailure as error:
        print(f"[L3 inspect] {error}", flush=True)
        failure_kind = "capability"
        termination_reason = "policy_error"
        stopped = True
    except InfrastructureFailure as error:
        infrastructure_error = error
    except Exception as error:
        # The message can come from an SDK that echoes the request, so it goes
        # through the same redaction the transcript uses before being surfaced.
        detail = _sanitize_for_transcript(str(error), _transcript_secrets(env))
        infrastructure_error = InfrastructureFailure(
            f"unexpected infrastructure failure: {type(error).__name__}: {detail}"
        )
    finally:
        finalize_error: BaseException | None = None
        try:
            if infrastructure_error is None:
                if stopped or not TASK_ENV.is_episode_end():
                    _mark_incomplete_episode_failed(TASK_ENV)
            if trace_dir:
                _write_transcript(
                    policy,
                    TASK_ENV,
                    env,
                    termination_reason=termination_reason,
                    failure_kind=(
                        "infrastructure"
                        if infrastructure_error is not None
                        else failure_kind
                    ),
                    error_message=(
                        str(infrastructure_error) if infrastructure_error is not None else None
                    ),
                    instruction=instruction,
                    turns=turns,
                )
            if infrastructure_error is None and policy is not None:
                print(f"[L3 inspect] {policy.calls} llm calls", flush=True)
        # InfrastructureFailure is not an Exception, and a finalization step must
        # not be able to escape and replace the error the episode already carries.
        except (Exception, InfrastructureFailure) as error:
            finalize_error = error
            print(f"[L3 inspect] finalize error: {error}", flush=True)
    if infrastructure_error is not None:
        raise infrastructure_error
    if finalize_error is not None:
        if isinstance(finalize_error, InfrastructureFailure):
            raise finalize_error
        detail = _sanitize_for_transcript(str(finalize_error), _transcript_secrets(env))
        raise InfrastructureFailure(
            "failed to finalize the episode: "
            f"{type(finalize_error).__name__}: {detail}"
        )


def eval_one_episode_batch(TASK_ENV: Any, model_client: Any) -> None:
    num_envs = int(getattr(TASK_ENV, "num_envs", 1) or 1)
    if num_envs > 1:
        raise InfrastructureFailure(
            f"RoboDojo started {num_envs} environments; RoboDojo_Agent_L3_Inspect is "
            "one conversation per environment. Set eval_batch=false so RoboDojo runs "
            "a single env."
        )
    eval_one_episode(TASK_ENV, model_client)


