"""RoboDojo official ``EvalEnv`` lifecycle conversion."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from openrsi.core.types import ActionChunk, EpisodeResult, ExecutionReceipt, Observation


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
            payload = dict(action.parameters)
            environment.take_action(payload)
            executed += 1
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
        success = bool(
            _single(getattr(environment, "success", getattr(environment, "eval_success", False)))
        )
        metrics = {
            "episode_score": getattr(environment, "episode_score", None),
        }
        return EpisodeResult(
            success=success,
            steps=int(_single(getattr(environment, "take_action_cnt", 0))),
            status="success" if success else "finished",
            metrics=metrics,
        )

    def action_schema(self, environment: Any) -> Mapping[str, Any]:
        return {
            "interface": "RoboDojo.EvalEnv.take_action",
            "action_type": "absolute_ee_or_joint",
            "fields": (
                "left_ee_pose",
                "left_ee_joint_state",
                "right_ee_pose",
                "right_ee_joint_state",
            ),
        }
