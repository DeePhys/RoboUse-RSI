# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""ICL single-environment execution loop for an upstream RoboDojo env."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from robouse_rsi.config.icl import DialogueConfig, load_config
from robouse_rsi.evaluation.detection.action_tracking import TrackingGuard, tracking_receipt
from robouse_rsi.execution.policies.failure import PolicyServiceError, policy_call
from robouse_rsi.integrations.benchmarks.camera_calibration import capture_head_calibration
from robouse_rsi.integrations.benchmarks.camera_readiness import blank_cameras
from robouse_rsi.integrations.providers.responses_http import MAX_RETRY_AFTER_S
from robouse_rsi.runtime.runners.action_chunks import ActionChunkRunner


def _rpc_timeout_s(config: DialogueConfig) -> float:
    retry_delay = sum(
        max(min(2 ** (attempt - 1), 8), MAX_RETRY_AFTER_S)
        for attempt in range(1, config.max_transport_attempts)
    )
    return (config.max_action_corrections + 1) * (
        config.max_transport_attempts * (config.request_timeout_s + 2) + retry_delay
    ) + 60


def _plain(action: dict) -> dict:
    return {key: np.asarray(value).tolist() for key, value in action.items()}


def _ready_observation(env):
    attempts = []
    for attempt in range(31):
        observation = env.get_obs()
        bad = blank_cameras({0: observation})
        if not bad:
            # The native environment may reuse its observation dictionary between steps.
            return dict(observation)
        attempts.append({"attempt": attempt, "blank_cameras": bad})
    env._policy_failure = {
        "method": "camera_capture",
        "classification": "camera_capture_failure",
        "official_score": None,
        "attempts": attempts,
    }
    raise PolicyServiceError("Camera capture remained blank after 30 render-only retries")


def _finish_dialogue_budget(env, turns: int, limit: int) -> dict:
    """End a configured decision budget using the evaluator's actual state.

    A chunk can be shortened by tracking/IK guards, so exhausting the dialogue
    budget does not imply that the simulator step budget was reached. Do not
    pad the trajectory, change its step limit, or treat a normal budget as an
    infrastructure failure. The native evaluator still writes the score/video.
    """
    if env.num_envs != 1:
        raise ValueError("ICL dialogue budgets require one environment per session")
    rewards = env.reward_manager.get_reward(final_check=True)
    reward = float(rewards[0])
    if not np.isfinite(reward):
        raise ValueError("Cannot score a non-finite reward at the dialogue budget")
    env.success[0] = bool(reward > 1 - 1e-3)
    env.end_flag[0] = True
    env.get_obs_batch(env_idx_list=[0], last_frame=True)
    return {
        "execution_status": "budget_exhausted",
        "termination_reason": "max_dialogue_turns",
        "executed_steps": int(env.take_action_cnt[0]),
        "dialogue_turns": turns,
        "max_dialogue_turns": limit,
    }


class ICLExecution:
    """Apply the benchmark guard and attach feedback for each accepted control step."""

    def __init__(self, env, model_client, config):
        self.env = env
        self.client = model_client
        self.config = config
        self.step = 0

    def policy(self, operation, **kwargs):
        return policy_call(self.env, self.client, operation, **kwargs)

    def start(self):
        env, model_client, config = self.env, self.client, self.config
        self.step = 0
        # The EE policy produces poses, but the simulator dispatches the IK result.
        # Install the execution-side guard in the same process that solves IK so a
        # discontinuous target is rejected before interpolation or queue mutation.
        env.ik_continuity_guard = None
        if config.ik_continuity_guard:
            if getattr(env, "num_envs", 1) != 1:
                raise ValueError("IK continuity guard requires one environment per Astra session")
            from robouse_rsi.evaluation.detection.ik_continuity import IKContinuityGuard
            from robouse_rsi.runtime.recording.evidence import ik_recorder

            env.ik_continuity_guard = IKContinuityGuard(
                config.max_joint_increment_rad,
                recorder=ik_recorder(Path(env.save_dir) / "_ik_continuity.jsonl"),
            )
        if hasattr(model_client, "_client"):
            model_client._client.config.request_timeout_s = _rpc_timeout_s(config)
        policy_call(env, model_client, "reset")
        observation = _ready_observation(env)
        observation["astra_meta"] = {
            "step": 0,
            "max_episode_steps": int(env.step_lim),
        }
        if config.include_head_calibration:
            observation["astra_meta"]["head_calibration_context"] = capture_head_calibration(
                env, observation
            )
        policy_call(env, model_client, "update_obs", obs=observation)

    def propose(self, turn):
        return self.policy("get_action")

    def ended(self):
        return self.env.is_episode_end()

    def execute(self, actions):
        from robouse_rsi.evaluation.detection.ik_continuity import IKContinuityError

        env = self.env
        tracking = TrackingGuard() if os.environ.get("ASTRA_TRACKING_GUARD", "1") == "1" else None
        for action_index, action in enumerate(actions):
            if env.is_episode_end():
                break
            if env.ik_continuity_guard is None:
                env.take_action(action)
            else:
                try:
                    env.take_action(action)
                except IKContinuityError as exc:
                    # The rejected proposal consumed no simulator step. Tell
                    # the policy about the exact rejected index so it can
                    # commit a zero-step receipt and replan from the same
                    # observation.
                    event = dict(
                        exc.event,
                        action_index=action_index,
                        discarded_commands=len(actions) - action_index,
                    )
                    self.policy(
                        "notify_action_rejection",
                        obs={"step": self.step, "event": event},
                    )
                    break
            self.step += 1
            observation = _ready_observation(env)
            observation["astra_meta"] = {
                "step": self.step,
                "max_episode_steps": int(env.step_lim),
                "executed_action": _plain(action),
            }
            interrupted = tracking is not None and tracking.observe(
                tracking_receipt(action, observation["state"])
            )
            if interrupted and action_index + 1 < len(actions):
                observation["astra_meta"]["controller_event"] = {
                    "type": "chunk_interrupted_tracking_error",
                    "discarded_commands": len(actions) - action_index - 1,
                    "reason": "Two consecutive large arm target residuals; reobserve and replan.",
                }
            self.policy("update_obs", obs=observation)
            if interrupted:
                break

    def finish(self, turns, budget_exhausted):
        termination = (
            _finish_dialogue_budget(self.env, turns, self.config.max_turns)
            if budget_exhausted
            else None
        )
        self.policy("finalize")
        if termination is not None:
            self.env._rollout_termination = termination


def eval_one_episode(env, model_client, *, workflow=None) -> None:
    config = load_config(os.environ.get("ASTRA_HARNESS_CONFIG"))
    method = getattr(config, "rollout_method", None)
    if workflow is None and method is not None:
        from robouse_rsi.orchestration.registry import builtin_workflows

        workflow = builtin_workflows().build(method, context_kind="action_chunks")
    execution = ICLExecution(env, model_client, config)
    ActionChunkRunner(execution, config.max_turns).run(workflow)
