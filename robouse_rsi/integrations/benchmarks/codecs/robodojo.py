"""RoboDojo official ``EvalEnv`` lifecycle conversion."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from robouse_rsi.core.types import ActionChunk, EpisodeResult, ExecutionReceipt, Observation


def _single(value):
    if hasattr(value, "__len__") and not isinstance(value, (str, bytes, dict)):
        if len(value) != 1:
            raise ValueError("Use a separate BenchmarkSession per environment")
        return value[0]
    return value


class RoboDojoCodec:
    def reset(self, environment, **options):
        self.__dict__.pop("_native_observation", None)
        environment.reset(**options)
        self.prepare_evaluation(environment)

    def prepare_evaluation(self, environment):
        if getattr(environment, "evaluation_prepared", False):
            return
        # Official run_eval registers reward predicates after reset, before the
        # first terminal check. Without this, an empty predicate set scores 1.
        if hasattr(environment, "run_reward"):
            environment.run_reward()
        if hasattr(environment, "get_score"):
            environment.get_score()

    def observe(self, environment):
        raw = environment.get_obs()
        if raw is None:
            raise RuntimeError("Reset the benchmark before observing")
        observation = self.observation(raw)
        if hasattr(environment, "take_action_cnt"):
            observation = replace(observation, step=int(_single(environment.take_action_cnt)))
        limit = getattr(environment, "step_lim", observation.episode_step_limit)
        return replace(
            observation, episode_step_limit=int(_single(limit)) if limit is not None else None
        )

    def observation(self, raw_observation: Any) -> Observation:
        self._native_observation = raw_observation
        raw = raw_observation if isinstance(raw_observation, Mapping) else {"raw": raw_observation}
        vision = raw.get("vision", raw)
        images = {
            "overview": vision.get("cam_head"),
            "left_hand": vision.get("cam_left_wrist"),
            "right_hand": vision.get("cam_right_wrist"),
        }
        return Observation(
            instruction=str(raw.get("instruction", "")),
            step=int(raw.get("astra_meta", {}).get("step", raw.get("step", 0))),
            images={
                key: value.get("color") if isinstance(value, Mapping) else value
                for key, value in images.items()
                if value is not None
            },
            robot_state=raw.get("state", {}),
            episode_step_limit=raw.get("max_episode_steps"),
        )

    def native_observation(self, environment):
        """Native policy input for the last observed frame, never a memory payload."""
        if not hasattr(self, "_native_observation"):
            raise RuntimeError("Observe the benchmark before requesting native model input")
        return self._native_observation

    def execute(self, environment: Any, chunk: ActionChunk) -> ExecutionReceipt:
        self.__dict__.pop("_native_observation", None)
        executed = 0
        for action in chunk.actions:
            if environment.is_episode_end():
                break
            from robouse_rsi.integrations.benchmarks.recording import capture, record_transition

            self._action_fields = tuple(action.parameters)
            captured = capture(self, environment)
            payload = dict(action.parameters)
            before = int(_single(getattr(environment, "take_action_cnt", executed)))
            environment.take_action(payload)
            after = int(_single(getattr(environment, "take_action_cnt", before + 1)))
            if after - before not in (0, 1):
                raise ValueError("Single native action changed the control step by more than one")
            executed += after - before
            if after - before == 1:
                record_transition(self, environment, captured, payload)
            if after == before:
                break
            if environment.is_episode_end():
                break
        return ExecutionReceipt(
            requested=len(chunk.actions),
            executed=executed,
            status="completed" if executed == len(chunk.actions) else "episode_finished",
            final_step=int(_single(getattr(environment, "take_action_cnt", executed))),
        )

    def episode_done(self, environment: Any) -> bool:
        return bool(environment.is_episode_end())

    def result(self, environment: Any) -> EpisodeResult:
        # EvalEnv.success starts True and tracks active/valid environments. It
        # is not a success verdict before episode termination.
        if hasattr(environment, "reward_manager"):
            score = float(_single(environment.reward_manager.get_reward(final_check=True)))
            success = score > 1 - 1e-3
            metrics = {"episode_score": score}
        else:
            success = bool(
                _single(
                    getattr(environment, "success", getattr(environment, "eval_success", False))
                )
            )
            if hasattr(environment, "end_flag"):
                success = success and bool(_single(environment.end_flag))
            metrics = {"episode_score": getattr(environment, "episode_score", None)}
        return EpisodeResult(
            success=success,
            steps=int(_single(getattr(environment, "take_action_cnt", 0))),
            status="success" if success else "finished",
            metrics=metrics,
        )

    def action_schema(self, environment: Any) -> Mapping[str, Any]:
        return {
            "interface": "RoboDojo.EvalEnv.take_action",
            "action_type": (
                "absolute_ee"
                if any(name.endswith("_ee_pose") for name in getattr(self, "_action_fields", ()))
                else "joint"
                if hasattr(self, "_action_fields")
                else "absolute_ee_or_joint"
            ),
            "fields": getattr(
                self,
                "_action_fields",
                (
                    "left_ee_pose",
                    "left_ee_joint_state",
                    "right_ee_pose",
                    "right_ee_joint_state",
                ),
            ),
        }
