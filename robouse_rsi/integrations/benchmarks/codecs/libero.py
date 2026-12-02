"""Public LIBERO sensors and native OSC commands in the common episode contract."""

import numpy as np

from robouse_rsi.core.types import EpisodeResult, ExecutionReceipt, Observation


class LiberoCodec:
    def reset(self, env, **options):
        env.reset(**options)

    def observe(self, env):
        raw = env.observation
        if raw is None:
            raise RuntimeError("Reset before observing")
        state = np.asarray(raw["states"])
        return Observation(
            str(raw["task_descriptions"]),
            env.steps,
            images={
                "overview": np.ascontiguousarray(raw["main_images"][:, ::-1]),
                "wrist": np.ascontiguousarray(raw["wrist_images"][:, ::-1]),
            },
            robot_state={"states": state, "eef_pose": state[:6], "gripper_qpos": state[6:8]},
            episode_step_limit=env.max_steps,
        )

    def native_observation(self, env):
        return env.observation

    def execute(self, env, chunk):
        count = 0
        for action in chunk.actions:
            if self.episode_done(env):
                break
            if (
                action.actuator != "robot"
                or action.command != "native"
                or set(action.parameters) != {"value"}
            ):
                raise ValueError('LIBERO expects {"value": [dx, dy, dz, rx, ry, rz, gripper]}')
            from robouse_rsi.integrations.benchmarks.recording import capture, record_transition

            captured = capture(self, env)
            env.step(action.parameters["value"])
            record_transition(self, env, captured, action.parameters["value"])
            count += 1
        return ExecutionReceipt(
            len(chunk.actions),
            count,
            "completed" if count == len(chunk.actions) else "episode_finished",
            final_step=env.steps,
        )

    def episode_done(self, env):
        return env.terminated or env.truncated

    def result(self, env):
        return EpisodeResult(
            env.terminated,
            env.steps,
            "success" if env.terminated else "finished" if env.truncated else "running",
            {"terminated": env.terminated, "truncated": env.truncated, **env.identity},
        )

    def action_schema(self, env):
        return {
            "interface": "LIBERO-PRO OSC_POSE",
            "action_dim": 7,
            "fields": ["dx", "dy", "dz", "rx", "ry", "rz", "gripper"],
            "translation_scale": 0.05,
            "rotation_scale": 0.5,
            "gripper": "-1 opens, +1 closes",
            "native_command_schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "value": {
                        "type": "array",
                        "minItems": 7,
                        "maxItems": 7,
                        "items": {"type": "number", "minimum": -1, "maximum": 1},
                    }
                },
                "required": ["value"],
            },
            "native_command_example": {"value": [0, 0, 0, 0, 0, 0, -1]},
        }
