"""Shared environment, observations and model replies for RoboProbe joint-policy tests."""

from __future__ import annotations

import json

import numpy as np

from robouse_rsi.config.robotics.robodojo_x5 import JOINT_CHANNELS
from robouse_rsi.core.types import Observation
from robouse_rsi.methods.robo_probe.policy.joint import JointAgentPolicy
from robouse_rsi.robotics.motion.actions import ActionSpec

DEFAULT_ENDPOINT = "https://api.openai.com/v1"
DEFAULT_API_VERSION = "2024-03-01-preview"
DEFAULT_MODEL = "gpt-6-astra"
DEFAULT_KEY_ENV = "OPENAI_API_KEY"


def _env(overrides=None):
    """A complete client env: the host is required, so tests must name one."""
    env = {"L3_INSPECT_BASE_URL": DEFAULT_ENDPOINT}
    if overrides:
        env.update(overrides)
    return env


def _observation(
    step: int = 0, *, metadata: dict | None = None, remaining_steps: int | None = None
) -> Observation:
    return Observation(
        images={"head": np.zeros((4, 4, 3), dtype=np.uint8)},
        robot_state={
            "left_arm_joint_state": np.zeros(6, dtype=np.float32),
            "left_ee_joint_state": np.ones(1, dtype=np.float32),
            "right_arm_joint_state": np.zeros(6, dtype=np.float32),
            "right_ee_joint_state": np.ones(1, dtype=np.float32),
        },
        instruction="pick up the block",
        step=step,
        episode_step_limit=None if remaining_steps is None else step + remaining_steps,
        metadata=dict(metadata or {}),
    )


def _spec(control_hz: float = 25.0) -> ActionSpec:
    labels = tuple(
        [f"left_joint{i}" for i in range(1, 7)]
        + ["left_gripper"]
        + [f"right_joint{i}" for i in range(1, 7)]
        + ["right_gripper"]
    )
    return ActionSpec(
        channels=JOINT_CHANNELS,
        labels=labels,
        low=np.array([-10.0] * 6 + [0.0] + [-10.0] * 6 + [0.0]),
        high=np.array([10.0] * 5 + [3.14, 1.0] + [10.0] * 5 + [3.14, 1.0]),
        control_hz=control_hz,
        docs="dual ARX X5",
        max_step=(0.2,) * 6 + (1.0,) + (0.2,) * 6 + (1.0,),
    )


def _move(targets=None, *, note="at rest; move one joint", text=None, call_id="call-move"):
    return {
        "choices": [
            {
                "message": {
                    "content": text,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": "move_joints",
                                "arguments": json.dumps(
                                    {
                                        "targets": targets or {"left_joint1": 0.0},
                                        "note": note,
                                    }
                                ),
                            },
                        }
                    ],
                }
            }
        ]
    }


class _RecordingClient:
    """Minimal stand-in for AzureAgentClient.complete()."""

    def __init__(self, payloads: list[dict], *, seen: list[dict] | None = None):
        self._queue = list(payloads)
        self.seen = [] if seen is None else seen

    def complete(self, messages, tools):
        # A snapshot, because the policy keeps appending to the same list.
        self.seen.append({"messages": list(messages), "tools": tools})
        if not self._queue:
            raise RuntimeError("no more mocked completions")
        return self._queue.pop(0)


def _policy(payloads, *, env=None, seen=None):
    # The model and the api_version are deliberately not pinned here: they come
    # from whichever planner the env names, and pinning them would make a test
    # that selects a planner silently keep the default model.
    config = {
        "L3_INSPECT_BASE_URL": DEFAULT_ENDPOINT,
        "L3_INSPECT_API_KEY_ENV": DEFAULT_KEY_ENV,
        DEFAULT_KEY_ENV: "secret",
    }
    if env:
        config.update(env)
    client = _RecordingClient(payloads, seen=seen)
    return JointAgentPolicy(action_spec=_spec(), env=config, client=client)
