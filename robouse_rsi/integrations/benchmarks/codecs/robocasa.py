from dataclasses import replace

import numpy as np

from robouse_rsi.core.types import EpisodeResult, ExecutionReceipt, Observation
from robouse_rsi.integrations.benchmarks.recording import capture, record_transition


def to_environment_action(action: np.ndarray, env_action_dim: int) -> np.ndarray:
    """Adapt an arm-only policy action or pass through a native mobile action."""
    action = np.asarray(action)
    if action.shape == (12,):
        if env_action_dim != 12:
            raise RuntimeError(
                f"remote policy returned a 12-dim action but the RoboCasa environment is "
                f"{env_action_dim}-dim"
            )
        return action
    if action.shape != (7,):
        raise RuntimeError(
            f"remote policy action must have shape (7,) or (12,), got {action.shape}"
        )
    return arm_to_environment_action(action, env_action_dim)


def arm_to_environment_action(action: np.ndarray, env_action_dim: int) -> np.ndarray:
    """Map a 7-D arm command to the benchmark, keeping the mobile base stationary."""
    action = np.asarray(action)
    if action.shape != (7,):
        raise RuntimeError(f"remote policy action must have shape (7,), got {action.shape}")
    if env_action_dim == 7:
        return action
    if env_action_dim == 12:
        mobile = np.asarray([0.0, 0.0, 0.0, 0.0, -1.0], dtype=action.dtype)
        return np.concatenate((action, mobile))
    raise RuntimeError(f"unsupported RoboCasa environment action dimension: {env_action_dim}")


class RoboCasaCodec:
    def __init__(self):
        self.steps = 0
        self.done = False
        self.last_observation = None

    def reset(self, environment, **options):
        self.__dict__.pop("_native_observation", None)
        self.last_observation = environment.reset(**options)
        self.steps = 0
        self.done = False

    def observe(self, environment):
        if self.last_observation is None:
            raise RuntimeError("Reset the benchmark before observing")
        observation = self.observation(self.last_observation)
        limit = getattr(environment, "horizon", observation.episode_step_limit)
        return replace(observation, episode_step_limit=int(limit) if limit is not None else None)

    def observation(self, raw):
        self._native_observation = raw
        return Observation(
            instruction=str(raw.get("instruction", "")),
            step=self.steps,
            images={k: v for k, v in raw.items() if k.endswith("_image")},
            robot_state={
                k: v for k, v in raw.items() if k.startswith("robot") and not k.endswith("_image")
            },
            episode_step_limit=raw.get("max_episode_steps"),
        )

    def native_observation(self, environment):
        """Native policy input for the last observed frame, never a memory payload."""
        if not hasattr(self, "_native_observation"):
            raise RuntimeError("Observe the benchmark before requesting native model input")
        return self._native_observation

    def execute(self, env, chunk):
        self.__dict__.pop("_native_observation", None)
        executed = 0
        for action in chunk.actions:
            if self.episode_done(env):
                break
            captured = capture(self, env)
            self.last_observation, _, self.done, _ = env.step(action.parameters["value"])
            executed += 1
            self.steps += 1
            record_transition(self, env, captured, action.parameters["value"])
        return ExecutionReceipt(
            len(chunk.actions),
            executed,
            "completed" if executed == len(chunk.actions) else "episode_finished",
            final_step=self.steps,
        )

    def episode_done(self, env):
        return bool(
            self.done or env._check_success() or self.steps >= getattr(env, "horizon", 1000)
        )

    def result(self, env):
        success = bool(env._check_success())
        if success:
            status = "success"
        elif self.episode_done(env):
            status = "finished"
        else:
            status = "running"
        return EpisodeResult(
            success,
            self.steps,
            status,
        )

    def action_schema(self, env):
        return {
            "interface": "RoboCasa.step",
            "action_type": "control_vector",
            "action_dim": int(env.action_dim),
        }
