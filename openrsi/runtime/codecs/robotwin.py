"""RoboTwin 2.0 official ``Base_Task`` lifecycle conversion."""

from __future__ import annotations

from typing import Any, Mapping

from openrsi.runtime.types import ActionChunk, EpisodeResult, ExecutionReceipt, Observation


class RoboTwinCodec:
    def __init__(self, action_type: str = "delta_ee") -> None:
        if action_type not in ("qpos", "ee", "delta_ee"):
            raise ValueError("RoboTwin action_type must be qpos, ee or delta_ee")
        self.action_type = action_type

    def observation(self, raw_observation: Any) -> Observation:
        raw = raw_observation if isinstance(raw_observation, Mapping) else {"raw": raw_observation}
        images = {
            "overview": raw.get("head_camera"),
            "left_hand": raw.get("left_camera"),
            "right_hand": raw.get("right_camera"),
        }
        return Observation(
            instruction=str(raw.get("instruction", "")),
            step=int(raw.get("step", 0)),
            images={key: value for key, value in images.items() if value is not None},
            robot_state=raw.get("joint_action", raw.get("state", {})),
            environment_state=raw,
        )

    def execute(self, environment: Any, chunk: ActionChunk) -> ExecutionReceipt:
        executed = 0
        for action in chunk.actions:
            payload = action.parameters.get("value", action.parameters)
            environment.take_action(payload, action_type=self.action_type)
            executed += 1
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
            status="success" if success else "step_limit",
        )

    def action_schema(self, environment: Any) -> Mapping[str, Any]:
        return {
            "interface": "RoboTwin.Base_Task.take_action",
            "action_type": self.action_type,
        }
