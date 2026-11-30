"""Persistent session lifecycle and model/robot boundary regression tests."""

import threading

import numpy as np
import pytest

from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.core.types import Observation
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.integrations.models.pi05_rlinf import decode_actions, encode_observation
from robouse_rsi.orchestration.agents.native_tools import NativeToolAgent
from robouse_rsi.orchestration.agents.policies import DecisionPolicy
from robouse_rsi.orchestration.agents.runner import AgentRunner


def test_terminal_receipt_is_delivered_on_owner_thread():
    class Service:
        calls = []

        def call(self, payload, *, operation, **options):
            self.calls.append((operation, payload))
            if operation == "next":
                return {"kind": "call", "name": "advance", "id": "native-1", "arguments": {}}
            return {"closed": True}

    service = Service()
    agent = NativeToolAgent(service, DecisionPolicy("Do the task", ("advance",)))
    state = {"step": 0}
    owner = threading.get_ident()
    tools = CapabilityRegistry()

    def advance(args, context):
        assert threading.get_ident() == owner
        state["step"] += 1
        return ToolOutcome("completed", 1, {"observed_value": 146})

    tools.register(Capability("advance", "step", {"type": "object"}, "motion"), advance)
    runner = AgentRunner(
        agent=agent,
        tools=tools,
        observe=lambda: Observation("test", state["step"]),
        episode_done=lambda: state["step"] == 1,
    )
    result = runner.run()
    assert result.status == "environment_terminal"
    assert [op for op, _ in service.calls] == ["next", "finish"]
    feedback = service.calls[-1][1]["feedback"]
    assert len(feedback) == 1 and feedback[0]["id"] == "native-1"
    assert feedback[0]["evidence"]["outcome"]["data"]["observed_value"] == 146
    assert feedback[0]["evidence"]["step"] == 1


def test_rlinf_action_and_state_order_round_trip():
    state = np.arange(14, dtype=np.float32)
    native = decode_actions(state.reshape(1, 1, 14))
    assert len(native) == 1
    np.testing.assert_equal(native[0]["right_arm_joint_state"], np.arange(6, 12))
    np.testing.assert_equal(native[0]["left_ee_joint_state"], [12])
    image = np.zeros((8, 12, 3), dtype=np.uint8)
    obs = {
        "state": native[0],
        "instruction": "pick up",
        "vision": {
            name: {"color": image} for name in ("cam_head", "cam_left_wrist", "cam_right_wrist")
        },
    }
    encoded = encode_observation(obs)
    np.testing.assert_equal(encoded["states"], state[None])
    assert encoded["main_images"].shape == (1, 8, 12, 3)
    for invalid in (np.zeros((2, 50, 14)), np.zeros((50, 13)), np.full((1, 14), np.nan)):
        with pytest.raises(ValueError):
            decode_actions(invalid)


def test_native_rejects_unbound_tool():
    from robouse_rsi.core.decisions import DecisionInput

    class Service:
        def call(self, *args, **kwargs):
            return {"kind": "call", "name": "shell", "id": "bad", "arguments": {}}

    agent = NativeToolAgent(Service(), DecisionPolicy("act"))
    with pytest.raises(ValueError, match="disallowed"):
        agent.decide(DecisionInput(Observation("test", 0)))


def test_checkpoint_interleaved_layout_preserves_arm_and_gripper_identity():
    # Grippers occupy indices 6 and 13 in the actual checkpoint norm statistics.
    trained = np.array([1, 2, 3, 4, 5, 6, 0.2, 7, 8, 9, 10, 11, 12, 0.8], dtype=np.float32)
    action = decode_actions(trained[None], "interleaved")[0]
    np.testing.assert_equal(action["right_arm_joint_state"], np.arange(7, 13))
    np.testing.assert_allclose(action["left_ee_joint_state"], [0.2])
    np.testing.assert_allclose(action["right_ee_joint_state"], [0.8])
    image = np.zeros((8, 12, 3), dtype=np.uint8)
    encoded = encode_observation(
        {
            "state": action,
            "instruction": "pick up",
            "vision": {
                name: {"color": image} for name in ("cam_head", "cam_left_wrist", "cam_right_wrist")
            },
        },
        "interleaved",
    )
    np.testing.assert_equal(encoded["states"], trained[None])
