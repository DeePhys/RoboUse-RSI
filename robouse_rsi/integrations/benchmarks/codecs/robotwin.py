"""RoboTwin 2.0 official ``Base_Task`` lifecycle conversion."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from robouse_rsi.core.types import ActionChunk, EpisodeResult, ExecutionReceipt, Observation


class RoboTwinCodec:
    def __init__(self, action_type: str = "delta_ee") -> None:
        if action_type not in ("qpos", "ee", "delta_ee"):
            raise ValueError("RoboTwin action_type must be qpos, ee or delta_ee")
        self.action_type = action_type
        self.steps = 0

    def reset(self, environment, **options):
        self.__dict__.pop("_native_observation", None)
        environment.setup_demo(**options)
        self.steps = 0

    def observe(self, environment):
        raw = environment.get_obs()
        if raw is None:
            raise RuntimeError("Reset the benchmark before observing")
        observation = self.observation(raw)
        step = int(getattr(environment, "take_action_cnt", observation.step))
        limit = getattr(environment, "step_lim", observation.episode_step_limit)
        return replace(
            observation, step=step, episode_step_limit=int(limit) if limit is not None else None
        )

    def observation(self, raw_observation: Any) -> Observation:
        self._native_observation = raw_observation
        raw = raw_observation if isinstance(raw_observation, Mapping) else {"raw": raw_observation}
        vision = raw.get("observation", raw)
        images = {
            "overview": vision.get("head_camera"),
            "left_hand": vision.get("left_camera"),
            "right_hand": vision.get("right_camera"),
        }
        return Observation(
            instruction=str(raw.get("instruction", "")),
            step=int(raw.get("step", self.steps)),
            images={
                key: value.get("rgb") if isinstance(value, Mapping) else value
                for key, value in images.items()
                if value is not None
            },
            robot_state=raw.get("joint_action", raw.get("state", {})),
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
            if self.episode_done(environment):
                break
            from robouse_rsi.integrations.benchmarks.recording import capture, record_transition

            captured = capture(self, environment)
            payload = action.parameters.get("value", action.parameters)
            environment.take_action(payload, action_type=self.action_type)
            executed += 1
            self.steps = int(getattr(environment, "take_action_cnt", self.steps + 1))
            record_transition(self, environment, captured, payload)
            if self.episode_done(environment):
                break
        return ExecutionReceipt(
            requested=len(chunk.actions),
            executed=executed,
            status="completed" if executed == len(chunk.actions) else "episode_finished",
            final_step=int(getattr(environment, "take_action_cnt", executed)),
        )

    def episode_done(self, environment: Any) -> bool:
        if bool(environment.check_success()):
            return True
        return int(getattr(environment, "take_action_cnt", 0)) >= int(
            getattr(environment, "step_lim", 1000)
        )

    def result(self, environment: Any) -> EpisodeResult:
        success = bool(environment.check_success())
        return EpisodeResult(
            success=success,
            steps=int(getattr(environment, "take_action_cnt", 0)),
            status="success"
            if success
            else "step_limit"
            if self.episode_done(environment)
            else "running",
        )

    def action_schema(self, environment: Any) -> Mapping[str, Any]:
        return {
            "interface": "RoboTwin.Base_Task.take_action",
            "action_type": self.action_type,
        }
