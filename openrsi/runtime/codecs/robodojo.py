"""RoboDojo official ``EvalEnv`` lifecycle conversion."""

from __future__ import annotations

from typing import Any, Mapping

from openrsi.runtime.types import ActionChunk, EpisodeResult, ExecutionReceipt, Observation


class RoboDojoCodec:
    def observation(self, raw_observation: Any) -> Observation:
        raw = raw_observation if isinstance(raw_observation, Mapping) else {"raw": raw_observation}
        images = {
            "overview": raw.get("cam_head"),
            "left_hand": raw.get("cam_left_wrist"),
            "right_hand": raw.get("cam_right_wrist"),
        }
        return Observation(
            instruction=str(raw.get("instruction", "")),
            step=int(raw.get("astra_meta", {}).get("step", raw.get("step", 0))),
            images={key: value for key, value in images.items() if value is not None},
            robot_state=raw.get("state", {}),
            environment_state=raw,
        )

    def execute(self, environment: Any, chunk: ActionChunk) -> ExecutionReceipt:
        executed = 0
        for action in chunk.actions:
            payload = dict(action.parameters)
            payload.setdefault("mode", action.command)
            environment.take_action(payload)
            executed += 1
            if environment.is_episode_end():
                break
        return ExecutionReceipt(
            requested=len(chunk.actions),
            executed=executed,
            status="completed" if executed == len(chunk.actions) else "episode_finished",
            final_step=int(getattr(environment, "take_action_cnt", executed)),
        )

    def episode_done(self, environment: Any) -> bool:
        return bool(environment.is_episode_end())

    def result(self, environment: Any) -> EpisodeResult:
        success = bool(getattr(environment, "eval_success", False))
        metrics = {
            "episode_score": getattr(environment, "episode_score", None),
        }
        return EpisodeResult(
            success=success,
            steps=int(getattr(environment, "take_action_cnt", 0)),
            status="success" if success else "finished",
            metrics=metrics,
        )

    def action_schema(self, environment: Any) -> Mapping[str, Any]:
        return {
            "interface": "RoboDojo.EvalEnv.take_action",
            "action_type": "ee_delta",
            "fields": ("left", "left_gripper", "right", "right_gripper"),
        }
