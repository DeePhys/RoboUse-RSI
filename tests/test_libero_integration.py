"""Public sensor orientation, projection and terminal behavior for LIBERO-PRO."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from robouse_rsi.context.assembly.evidence import encode_evidence
from robouse_rsi.core.services import ServiceSpec
from robouse_rsi.core.types import Action, ActionChunk
from robouse_rsi.integrations.benchmarks.codecs.libero import LiberoCodec
from robouse_rsi.integrations.benchmarks.control.libero_bridge import (
    LiberoPrimitiveBridge,
    project_pixel,
)
from robouse_rsi.integrations.models.observation import policy_observation
from robouse_rsi.integrations.models.pi05_libero import decode_actions, encode_observation
from robouse_rsi.integrations.registry import builtin_registry


def environment():
    policy_image = np.arange(4 * 6 * 3, dtype=np.uint8).reshape(4, 6, 3)
    return SimpleNamespace(
        observation={
            "main_images": policy_image,
            "wrist_images": policy_image.copy(),
            "states": np.arange(8, dtype=np.float32),
            "task_descriptions": "pick the salad dressing",
        },
        steps=0,
        max_steps=10,
        terminated=False,
        truncated=False,
        identity={"benchmark": "libero_pro"},
    )


def test_registered_libero_tools_share_session_lifecycle(monkeypatch):
    env = environment()
    env.camera = Mock(side_effect=[("first", None, {}), ("second", None, {})])
    env.reset, env.close = Mock(), Mock()
    env.initial_observation, env.frames = {}, []
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.loading.create_environment", lambda *a, **kw: env
    )
    adapter = builtin_registry().create(ServiceSpec("benchmark", {"name": "libero_pro"}))
    adapter.start()
    assert "camera_frame" in adapter.read_operations
    assert adapter.call("camera_frame", {}, {}, None)["image"] == "first"
    assert adapter.call("execution_trace", {}, {}, None)["result"] == LiberoCodec().result(env)
    with ThreadPoolExecutor(1) as pool:
        for operation in ("observe", "camera_frame", "move_to", "execution_trace", "reset"):
            with pytest.raises(RuntimeError, match="creating thread"):
                pool.submit(adapter.call, operation, {}, {}, None).result()
        with pytest.raises(RuntimeError, match="creating thread"):
            pool.submit(adapter.close).result()
    env.reset.assert_not_called()
    env.close.assert_not_called()
    assert adapter.call("camera_frame", {}, {}, None)["image"] == "first"
    adapter.call("reset", {"seed": 1}, {}, None)
    env.reset.assert_called_once_with(seed=1)
    assert adapter.call("camera_frame", {}, {}, None)["image"] == "second"
    adapter.close()
    adapter.close()
    env.close.assert_called_once()
    for operation in ("camera_frame", "move_to", "execution_trace", "observe"):
        with pytest.raises(RuntimeError, match="not open"):
            adapter.call(operation, {}, {}, None)
    assert env.camera.call_count == 2


def test_policy_image_roundtrip_and_public_orientation():
    env = environment()
    obs = LiberoCodec().observe(env)
    np.testing.assert_array_equal(obs.images["overview"], env.observation["main_images"][:, ::-1])
    encoded = encode_observation(policy_observation(obs, "pick bottle", "libero"))
    np.testing.assert_array_equal(encoded["main_images"][0], env.observation["main_images"])
    assert encoded["states"].shape == (1, 8) and encoded["task_descriptions"] == ["pick bottle"]
    assert encoded["extra_view_images"] is None


def test_projection_uses_calibrated_mask_median_not_centroid():
    env = environment()
    depth = np.zeros((4, 6), np.float32)
    meta = {
        "depth_near": 1.0,
        "depth_far": 10.0,
        "intrinsic_K": np.eye(3),
        "extrinsic_cam2world": np.eye(4),
    }
    env.camera = lambda name: (np.zeros((4, 6, 3), np.uint8), depth, meta)
    bridge = LiberoPrimitiveBridge(env)
    assert project_pixel(depth, meta, 2, 3)["world_xyz"] == [3.0, 2.0, 1.0]
    mask = np.ones((4, 6), bool)
    assert bridge.call("back_project_mask", {"mask": mask})["world_xyz"] == [2.5, 1.5, 1.0]
    with pytest.raises(ValueError):
        project_pixel(depth, meta, -1, 0)
    with pytest.raises(ValueError):
        bridge.call("camera_frame", {"step": 9})


def test_high_resolution_images_are_attachments_not_json_arrays():
    env = environment()
    env.camera = lambda name: (np.zeros((4, 6, 3), np.uint8), np.zeros((4, 6)), {})
    env.raw_obs = lambda: {
        k: np.zeros(3) for k in ("robot0_eef_pos", "robot0_eef_quat", "robot0_gripper_qpos")
    }
    data, images = encode_evidence(LiberoPrimitiveBridge(env).call("view_env_state", {}))
    assert images and data["observation"]["images"]["agentview_high.png"] == {"attachment_index": 1}
    assert data["terminated"] is False


def test_native_terminal_stops_chunk_and_is_only_success_source():
    env = environment()
    codec = LiberoCodec()

    def step(action):
        env.steps += 1
        env.terminated = True

    env.step = step
    chunk = ActionChunk(tuple(Action("robot", "native", {"value": [0] * 7}) for _ in range(5)))
    receipt = codec.execute(env, chunk)
    assert receipt.executed == 1 and receipt.status == "episode_finished"
    assert codec.result(env).success
    env.terminated = False
    env.truncated = True
    assert not codec.result(env).success
    with pytest.raises(ValueError):
        decode_actions(np.zeros((5, 8)))


def test_prompt_file_preserves_policy_text_and_rejects_ambiguity(tmp_path):
    from robouse_rsi.orchestration.assembly.decision import decision_policy

    path = tmp_path / "prompt.md"
    path.write_text("Read memory, inspect images, act.")
    assert decision_policy({"instructions_file": str(path)}).instructions == path.read_text()
    with pytest.raises(ValueError, match="Choose"):
        decision_policy({"instructions_file": str(path), "instructions": "different"})


def test_contact_skill_stops_on_native_success_and_reports_it():
    from robouse_rsi.core.decisions import ToolCall, ToolExecutionContext
    from robouse_rsi.execution.actions.capabilities import PolicyBinding, RobotCapabilities
    from robouse_rsi.execution.skills.policy import register_policy_skill
    from robouse_rsi.execution.tools.capabilities import CapabilityRegistry

    env = environment()
    codec = LiberoCodec()

    def step(action):
        env.steps += 1
        env.terminated = env.steps >= 3

    env.step = step
    reset = []
    policy = PolicyBinding(
        lambda obs, instruction: ActionChunk(
            tuple(Action("robot", "native", {"value": [0] * 7}) for _ in range(5))
        ),
        lambda: reset.append(True),
    )
    robot = RobotCapabilities(env, codec, policies={"pi05": policy})
    registry = CapabilityRegistry()
    register_policy_skill(
        registry, robot, {"name": "contact", "policy": "pi05", "stop": None, "check_every": "chunk"}
    )
    _, handler = registry.resolve(ToolCall("contact-1", "contact", {"prompt": "contact"}))
    result = handler(
        {"prompt": "contact"},
        ToolExecutionContext("contact-1", robot.observe(), lambda: False, lambda record: None),
    )
    assert env.steps == result.executed_steps == 3
    assert result.data["task_success"] and result.data["success"]
    assert not result.data["grasp_detected"] and len(reset) == 2


def test_published_native_command_contract_executes_without_guessing():
    import jsonschema

    from robouse_rsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
    from robouse_rsi.robotics.representations.chunks import native_chunk

    for codec in (LiberoCodec(), StandardLiberoCodec()):
        env = environment()
        executed = []

        def step(action):
            executed.append(action)
            env.steps += 1

        env.step = step
        contract = codec.action_schema(env)
        command = contract["native_command_example"]
        jsonschema.validate(command, contract["native_command_schema"])
        receipt = codec.execute(env, native_chunk([command]))
        assert receipt.executed == 1 and executed == [command["value"]]
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({"action": command["value"]}, contract["native_command_schema"])
        with pytest.raises(ValueError, match='"value"'):
            codec.execute(env, native_chunk([{"action": command["value"]}]))
        assert env.steps == 1
