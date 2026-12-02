"""Shared action dialogue reuse and expert-context regression checks."""

import json
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.config.icl import DialogueConfig
from robouse_rsi.config.image_profiles import image_encoding
from robouse_rsi.execution.policies.action_dialogue import ActionDialogue
from robouse_rsi.utils.image.encoding import image_url
from robouse_rsi.utils.image.processing import prompt_image


def test_shared_dialogue_runs_another_action_format_without_roboicl(tmp_path, monkeypatch):
    """A scalar controller uses the same feedback and accounting without ICL hooks."""
    monkeypatch.setenv("ASTRA_LOG_DIR", str(tmp_path))
    camera_image = image_url(np.zeros((8, 8, 3), dtype=np.uint8))

    class ScalarObservation:
        cameras = ("cam_head",)

        def metadata(self, observation):
            return observation["meta"]

        def encode(self, observation, step):
            return {
                "step": step,
                "state": {"position": observation["position"]},
                "instruction": "move the slider",
                "images": {"cam_head": camera_image},
            }

        def tracking(self, action, state):
            return {"error": abs(action["target"] - state["position"])}

    class ScalarPolicy(ActionDialogue):
        def __init__(self, planner):
            config = DialogueConfig(
                predict_horizon=2,
                execute_horizon=2,
                feedback_frames=1,
                feedback_cameras=("cam_head",),
                cache_mode="omit",
            )
            super().__init__(
                {"provider": "injected", "planner": planner}, config, ScalarObservation()
            )
            self.base_prompt = "Control a scalar slider with act(actions, execution_note)."
            self.frozen_tools = [
                {
                    "type": "function",
                    "name": "act",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "actions": {"type": "array", "items": {"type": "number"}},
                            "execution_note": {"type": "string"},
                        },
                    },
                }
            ]

        def _convert_tensor(self, rows, state):
            return [{"target": float(row)} for row in rows]

    requests = []

    def generate(payload):
        requests.append(deepcopy(payload))
        return {
            "output": [
                {
                    "type": "function_call",
                    "name": "act",
                    "call_id": str(len(requests)),
                    "arguments": json.dumps({"actions": [1.0, 2.0], "execution_note": "advance"}),
                }
            ],
            "usage": {"input_tokens": 5, "output_tokens": 3},
        }

    policy = ScalarPolicy(SimpleNamespace(call=generate))
    try:
        policy.update_obs({"position": 0.0, "meta": {"step": 0}})
        actions = policy.get_action()
        assert actions == [{"target": 1.0}, {"target": 2.0}]
        policy.update_obs({"position": 1.0, "meta": {"step": 1, "executed_action": actions[0]}})
        policy.finalize()
        assert policy.live_memory.stats["captured_chunks"] == 1
        receipt = next(
            item for item in policy.messages if item.get("type") == "function_call_output"
        )
        assert json.loads(receipt["output"])["executed_steps"] == 1
        assert json.loads(receipt["output"])["unexecuted_steps"] == 1
        assert policy.reported_tokens == 8 and policy.pending_reserved_tokens == 0
        policy.reset()
        assert policy.archive == {} and policy.live_memory.records() == ()
        assert policy.reported_tokens == 8  # Resetting an episode does not reset the run budget.
    finally:
        policy.close()


@pytest.mark.parametrize("shots", [0, 1])
def test_expert_prefix_survives_episode_reset_without_executing_demo(tmp_path, monkeypatch, shots):
    from robouse_rsi.methods.robo_icl.policy import ICLAgent

    state = {
        f"{arm}_{field}": deepcopy(value)
        for arm in ("left", "right")
        for field, value in [
            ("ee_pose", [0.4, 0.1, 0.3, 1, 0, 0, 0]),
            ("ee_joint_state", [1.0]),
            ("arm_joint_state", [0.0] * 6),
        ]
    }
    pixels = np.zeros((8, 8, 3), dtype=np.uint8)
    head = prompt_image(image_url(pixels), image_encoding("thumbnail_jpeg"))
    row = [0.001, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1]
    demo = {
        "task": "align_blocks",
        "instruction": "align the blocks",
        "sha256": "a" * 64,
        "variant": "train_action_chunks_world_ee_delta_v1",
        "action_space": "ee_delta",
        "delta_frame": "world",
        "frequency": 25,
        "examples": [
            {
                "frame": i,
                "result_frame": i + 1,
                "action_step_interval_inclusive": [i, i],
                "action_tensor": [row],
                "state": state,
                "result_state": state,
                "head_image": head,
            }
            for i in range(5)
        ],
    }
    reference = tmp_path / "reference.json"
    reference.write_text(json.dumps(demo))
    monkeypatch.setenv("ASTRA_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.delenv("ASTRA_HARNESS_CONFIG", raising=False)
    monkeypatch.delenv("ROBOUSE_RSI_MEMORY_SELECTOR", raising=False)
    if shots:
        monkeypatch.setenv("ASTRA_DEMO_MANIFEST", str(reference))
    else:
        monkeypatch.delenv("ASTRA_DEMO_MANIFEST", raising=False)
    agent = ICLAgent({"provider": "injected"})
    try:
        prefixes = []
        for _ in range(2):
            agent.reset()
            agent.update_obs(
                {
                    "instruction": demo["instruction"],
                    "state": state,
                    "astra_meta": {"step": 0},
                    "vision": {
                        camera: {"color": pixels} for camera in agent.observation_adapter.cameras
                    },
                }
            )
            payload = agent.build_payload()
            prefixes.append(payload["input"][: agent.fixed_prefix_length])
            train_calls = [item for item in prefixes[-1] if item.get("type") == "function_call"]
            assert len(train_calls) == 5 * shots
            assert all(item["call_id"].startswith("train_") for item in train_calls)
            assert agent.ledger == [] and agent.decisions == [] and agent.request_count == 0
            assert agent.pending is None
        assert prefixes[0] == prefixes[1]
    finally:
        agent.close()
