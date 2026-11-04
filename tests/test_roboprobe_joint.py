"""RoboProbe component regression tests migrated with their algorithms."""

from __future__ import annotations

import base64
import io
import json
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from openrsi.components.agent.roboprobe.images import encode_jpeg_data_uri
from openrsi.components.agent.roboprobe.joint import JointAgentPolicy
from openrsi.config.roboprobe import client_config_from_env
from openrsi.core.roboprobe import (
    JOINT_CHANNELS,
    ActionChunk,
    ActionSpace,
    CapabilityFailure,
    InfrastructureFailure,
    Observation,
    Policy,
    RoboDojoActionSpec,
)

DEFAULT_ENDPOINT = "https://api.openai.com/v1"


DEFAULT_API_VERSION = "2024-03-01-preview"


DEFAULT_MODEL = "gpt-6-astra"


DEFAULT_KEY_ENV = "OPENAI_API_KEY"


DEFAULT_KEY_ENVS = "OPENAI_API_KEY,OPENAI_API_KEY_BACKUP"


def _env(overrides=None):
    """A complete client env: the host is required, so tests must name one."""
    env = {"L3_INSPECT_BASE_URL": DEFAULT_ENDPOINT}
    if overrides:
        env.update(overrides)
    return env


@pytest.fixture(autouse=True)
def _l3_inspect_base_url_for_eval_loop(monkeypatch):
    """eval_one_episode copies os.environ; refuse-to-start tests pass a dict."""
    monkeypatch.setenv("L3_INSPECT_BASE_URL", DEFAULT_ENDPOINT)


def _decode_jpeg_data_uri_for_test(data_uri: str) -> np.ndarray:
    """Round-trip helper for production encode-only JPEG transport."""
    prefix = "data:image/jpeg;base64,"
    if not data_uri.startswith(prefix):
        raise ValueError("expected a JPEG data URI")
    raw = base64.b64decode(data_uri[len(prefix) :])
    with Image.open(io.BytesIO(raw)) as image:
        return np.asarray(image.convert("RGB"), dtype=np.uint8)


def _observation(
    step: int = 0, *, extra: dict | None = None, remaining_steps: int | None = None
) -> Observation:
    return Observation(
        images={"head": np.zeros((4, 4, 3), dtype=np.uint8)},
        state={
            "left_arm_joint_state": np.zeros(6, dtype=np.float32),
            "left_ee_joint_state": np.ones(1, dtype=np.float32),
            "right_arm_joint_state": np.zeros(6, dtype=np.float32),
            "right_ee_joint_state": np.ones(1, dtype=np.float32),
        },
        instruction="pick up the block",
        step=step,
        remaining_steps=remaining_steps,
        extra=dict(extra or {}),
    )


def _spec(control_hz: float = 25.0) -> RoboDojoActionSpec:
    labels = tuple(
        [f"left_joint{i}" for i in range(1, 7)]
        + ["left_gripper"]
        + [f"right_joint{i}" for i in range(1, 7)]
        + ["right_gripper"]
    )
    return RoboDojoActionSpec(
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


def _stop(name, *, summary="", reason="", hindsight="none"):
    arguments = {"hindsight": hindsight}
    if name == "done":
        arguments["summary"] = summary or "finished"
    else:
        arguments["reason"] = reason or "stuck"
    return {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-stop",
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                }
            }
        ]
    }


def _unknown_tool(call_id="call-unknown", *, text="trying something"):
    return {
        "choices": [
            {
                "message": {
                    "content": text,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": "teleport", "arguments": "{}"},
                        }
                    ],
                }
            }
        ]
    }


def _assert_tool_calls_are_answered(messages):
    """Every assistant tool call is followed by its matching tool results."""
    pending: list[str] = []
    for message in messages:
        role = message.get("role")
        if role == "assistant" and message.get("tool_calls"):
            assert not pending, f"assistant tool calls left unanswered: {pending}"
            pending = [str(call["id"]) for call in message["tool_calls"]]
            continue
        if role == "tool":
            assert pending, "tool result without a preceding assistant tool call"
            assert message["tool_call_id"] == pending.pop(0)
            continue
        assert not pending, f"assistant tool calls left unanswered: {pending}"
    assert not pending, f"assistant tool calls left unanswered: {pending}"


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


def test_the_joint_action_space_has_fourteen_dimensions():
    space = ActionSpace(JOINT_CHANNELS)

    assert space.width == 14
    assert space.names == (
        "left_arm_joint_state",
        "left_ee_joint_state",
        "right_arm_joint_state",
        "right_ee_joint_state",
    )


def test_an_action_decodes_into_the_channels_the_environment_accepts():
    space = ActionSpace(JOINT_CHANNELS)

    action = space.decode(list(range(14)))

    assert set(action.data) == {name for name, _ in JOINT_CHANNELS}
    assert action.data["left_arm_joint_state"].tolist() == [0, 1, 2, 3, 4, 5]
    assert action.data["left_ee_joint_state"].tolist() == [6]
    assert action.data["right_ee_joint_state"].tolist() == [13]


def test_a_wrong_length_action_is_rejected_with_the_expected_order():
    space = ActionSpace(JOINT_CHANNELS)

    with pytest.raises(ValueError) as failure:
        space.decode([0.0, 1.0])

    message = str(failure.value)
    assert "expected 14" in message
    assert "left_arm_joint_state[0]" in message


def test_a_non_finite_action_is_rejected():
    with pytest.raises(ValueError, match="non-finite"):
        ActionSpace(JOINT_CHANNELS).decode([float("nan")] * 14)


def test_state_encodes_back_in_the_order_the_model_answers_in():
    space = ActionSpace(JOINT_CHANNELS)
    state = {
        "left_arm_joint_state": np.arange(6, dtype=np.float32),
        "left_ee_joint_state": np.array([0.5], dtype=np.float32),
        "right_arm_joint_state": np.zeros(6, dtype=np.float32),
        "right_ee_joint_state": np.array([1.0], dtype=np.float32),
    }

    assert space.encode(state) == [0, 1, 2, 3, 4, 5, 0.5, 0, 0, 0, 0, 0, 0, 1.0]


def test_an_empty_chunk_cannot_be_constructed():
    with pytest.raises(ValueError, match="at least one action"):
        ActionChunk(actions=[])


def test_rgb_jpeg_encoding_preserves_red_and_blue_pixels():
    red = np.zeros((2, 2, 3), dtype=np.uint8)
    red[:, :, 0] = 255
    blue = np.zeros((2, 2, 3), dtype=np.uint8)
    blue[:, :, 2] = 255

    decoded_red = _decode_jpeg_data_uri_for_test(encode_jpeg_data_uri(red))
    decoded_blue = _decode_jpeg_data_uri_for_test(encode_jpeg_data_uri(blue))

    assert decoded_red[0, 0, 0] == pytest.approx(255, abs=1)
    assert decoded_red[0, 0, 2] == pytest.approx(0, abs=1)
    assert decoded_blue[0, 0, 2] == pytest.approx(255, abs=1)
    assert decoded_blue[0, 0, 0] == pytest.approx(0, abs=1)


class _HTTPError(Exception):
    def __init__(
        self,
        status: int,
        *,
        retry_after: str | None = None,
        body: dict | None = None,
        message: str | None = None,
    ):
        self.status_code = status
        self.body = body
        self.response = SimpleNamespace(
            headers={"Retry-After": retry_after} if retry_after is not None else {}
        )
        super().__init__(message or f"provider HTTP {status}")


def test_joint_policy_satisfies_the_harness_contract():
    policy = _policy([])
    assert isinstance(policy, Policy)
    assert policy.__class__.__module__ == "openrsi.components.agent.roboprobe.joint"


def test_the_env_step_budget_is_reported_with_every_observation():
    """The budget that ends most episodes has to be visible to be managed."""
    seen = []
    policy = _policy([_move()], seen=seen)
    policy.act(_observation(remaining_steps=585))

    state_block = seen[0]["messages"][-1]["content"][0]["text"]
    assert "Env steps remaining before the episode ends: 585" in state_block


def test_an_unknown_env_step_budget_is_left_unsaid_rather_than_guessed():
    seen = []
    policy = _policy([_move()], seen=seen)
    policy.act(_observation(remaining_steps=None))

    state_block = seen[0]["messages"][-1]["content"][0]["text"]
    assert "Env steps remaining" not in state_block


def test_the_default_tools_are_move_joints_and_give_up():
    seen = []
    policy = _policy([_move()], seen=seen)
    policy.act(_observation())
    names = [tool["function"]["name"] for tool in seen[0]["tools"]]
    assert names == ["move_joints", "give_up"]
    assert "note" in seen[0]["tools"][0]["function"]["parameters"]["required"]
    move_description = seen[0]["tools"][0]["function"]["description"]
    assert "left_joint1: [-10, 10]" in move_description
    assert "left_gripper: [0, 1]" in move_description
    system = seen[0]["messages"][0]["content"]
    assert "controlling a real robot embodiment named 'robodojo-arx-x5'" in system
    # The step limit is the budget that ends most episodes, so it is named.
    assert "env steps remaining" in system
    assert system.endswith("Embodiment notes:\ndual ARX X5")


def test_the_system_prompt_does_not_advertise_the_llm_call_budget():
    """Naming a call budget prices every turn and buys back the price in reach.

    The budget still ends the episode, it is just not disclosed. Telling the
    model how few turns it has rewards covering more ground per turn, which is
    the opposite of the millimetre-scale corrections contact work needs, and
    measurably won: only 12% of grips closed after an approach of 10 mm or
    less. The env step limit stays, because it is spent by distance travelled
    rather than by turns taken, so reporting it does not price a turn.
    """
    seen = []
    policy = _policy([_move()], seen=seen)
    policy.act(_observation())
    system = seen[0]["messages"][0]["content"]
    assert "LLM call" not in system
    assert "100" not in system
    assert "budget" not in system


def test_successful_move_joints_appends_matching_tool_result_before_next_turn():
    policy = _policy([_move(), _move()])
    policy.act(_observation(0))
    tool_results = [message for message in policy._messages if message.get("role") == "tool"]
    assert len(tool_results) == 1
    assert tool_results[0]["tool_call_id"] == "call-move"
    assert tool_results[0]["content"] == "Accepted."

    policy.act(_observation(1))
    assert len([message for message in policy._messages if message.get("role") == "tool"]) == 2


def test_keep_all_images_is_the_default_and_does_not_rewrite_history():
    policy = _policy([_move(), _move()])
    policy.act(_observation(0))
    policy.act(_observation(1))

    observation_messages = [
        message
        for message in policy._messages
        if message.get("role") == "user" and isinstance(message.get("content"), list)
    ]
    assert len(observation_messages) == 2
    for message in observation_messages:
        assert any(part.get("type") == "image_url" for part in message["content"])
    assert policy.audit_config()["policy_config"]["keep_all_images"] is True
    assert policy.audit_config()["policy_config"]["cache_session_id"]


def test_image_horizon_stubs_older_camera_images_when_keep_all_images_is_off():
    policy = _policy(
        [_move(), _move()],
        env={"L3_INSPECT_KEEP_ALL_IMAGES": "0", "L3_INSPECT_IMAGE_HORIZON": "1"},
    )
    policy.act(_observation(0))
    policy.act(_observation(1))

    observation_messages = [
        message
        for message in policy._messages
        if message.get("role") == "user" and isinstance(message.get("content"), list)
    ]
    assert len(observation_messages) == 2
    assert not any(part.get("type") == "image_url" for part in observation_messages[0]["content"])
    assert any(part.get("type") == "image_url" for part in observation_messages[1]["content"])
    assert policy.audit_config()["policy_config"]["keep_all_images"] is False
    assert policy.audit_config()["policy_config"]["cache_session_id"] is None


def test_an_image_horizon_below_one_is_rejected_before_any_llm_call():
    seen = []

    for value in ("0", "-1"):
        with pytest.raises(InfrastructureFailure, match="L3_INSPECT_IMAGE_HORIZON"):
            _policy(
                [_move()],
                env={"L3_INSPECT_KEEP_ALL_IMAGES": "0", "L3_INSPECT_IMAGE_HORIZON": value},
                seen=seen,
            )

    assert seen == []
    assert (
        _policy(
            [],
            env={"L3_INSPECT_KEEP_ALL_IMAGES": "0", "L3_INSPECT_IMAGE_HORIZON": "1"},
        )
        is not None
    )


def test_repair_stops_when_the_global_call_budget_is_exhausted():
    policy = _policy([_move({"not_a_joint": 0.1}), _move()], env={"L3_INSPECT_MAX_LLM_CALLS": "1"})

    chunk = policy.act(_observation())

    assert chunk.actions[0].meta["stop_reason"] == "give_up"
    assert policy.calls == 1


def test_empty_model_responses_are_repaired_before_capability_failure():
    empty = {"choices": [{"message": {"content": None, "tool_calls": []}}]}
    policy = _policy([empty, _move()])

    policy.act(_observation())

    user_text = []
    for message in policy._messages:
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            user_text.append(content)
        elif isinstance(content, list):
            user_text.extend(part.get("text", "") for part in content if part.get("text"))
    assert any("empty response" in text.lower() for text in user_text)


def test_float_images_are_rejected_at_encode_time():
    with pytest.raises(ValueError, match="floating point"):
        encode_jpeg_data_uri(np.zeros((2, 2, 3), dtype=np.float32))


def test_named_targets_use_local_speed_limited_interpolation():
    policy = _policy([_move({"left_joint1": 0.4}, text="inching")])

    chunk = policy.act(_observation())

    assert len(chunk) == 2
    last = chunk.actions[-1].data["left_arm_joint_state"]
    assert last[0] == pytest.approx(0.4)
    assert last[1:].tolist() == pytest.approx([0, 0, 0, 0, 0])
    assert chunk.actions[-1].meta.get("chunk_final") is True
    assert chunk.control_hz == 25.0
    assert policy.calls == 1


def _reordered_label_spec() -> RoboDojoActionSpec:
    """A spec whose label numbering deliberately disagrees with channel order."""
    return replace(
        _spec(),
        labels=tuple(
            [f"left_joint{i}" for i in (6, 5, 4, 3, 2, 1)]
            + ["left_gripper"]
            + [f"right_joint{i}" for i in (6, 5, 4, 3, 2, 1)]
            + ["right_gripper"]
        ),
    )


def test_named_targets_map_to_channel_position_not_label_numbering():
    client = _RecordingClient([_move({"left_joint6": 0.4})])
    policy = JointAgentPolicy(
        action_spec=_reordered_label_spec(),
        env=_env({DEFAULT_KEY_ENV: "secret"}),
        client=client,
    )
    observation = replace(
        _observation(),
        state={
            "left_arm_joint_state": np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6], dtype=np.float32),
            "left_ee_joint_state": np.array([0.7], dtype=np.float32),
            "right_arm_joint_state": np.zeros(6, dtype=np.float32),
            "right_ee_joint_state": np.array([0.9], dtype=np.float32),
        },
    )

    chunk = policy.act(observation)

    last = chunk.actions[-1].data["left_arm_joint_state"]
    assert last.tolist() == pytest.approx([0.4, 0.2, 0.3, 0.4, 0.5, 0.6])
    assert chunk.actions[-1].data["left_ee_joint_state"].tolist() == pytest.approx([0.7])


def test_state_text_reads_channels_in_position_order_under_reordered_labels():
    seen = []
    client = _RecordingClient([_move({"left_joint6": 0.0})], seen=seen)
    policy = JointAgentPolicy(
        action_spec=_reordered_label_spec(),
        env=_env({DEFAULT_KEY_ENV: "secret"}),
        client=client,
    )
    observation = replace(
        _observation(),
        state={
            "left_arm_joint_state": np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6], dtype=np.float32),
            "left_ee_joint_state": np.array([0.7], dtype=np.float32),
            "right_arm_joint_state": np.zeros(6, dtype=np.float32),
            "right_ee_joint_state": np.array([0.9], dtype=np.float32),
        },
    )

    policy.act(observation)

    text = seen[0]["messages"][2]["content"][0]["text"]
    assert "left_joint6=0.1000" in text
    assert "left_joint1=0.6000" in text
    assert "left_gripper=0.7000" in text
    assert "right_gripper=0.9000" in text


def test_a_stop_chunk_holds_the_observed_channels_under_reordered_labels():
    client = _RecordingClient([_stop("give_up", reason="stuck")])
    policy = JointAgentPolicy(
        action_spec=_reordered_label_spec(),
        env=_env({DEFAULT_KEY_ENV: "secret"}),
        client=client,
    )
    observation = replace(
        _observation(),
        state={
            "left_arm_joint_state": np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6], dtype=np.float32),
            "left_ee_joint_state": np.array([0.7], dtype=np.float32),
            "right_arm_joint_state": np.zeros(6, dtype=np.float32),
            "right_ee_joint_state": np.array([0.9], dtype=np.float32),
        },
    )

    chunk = policy.act(observation)

    np.testing.assert_allclose(
        chunk.actions[0].data["left_arm_joint_state"],
        observation.state["left_arm_joint_state"],
    )
    np.testing.assert_allclose(
        chunk.actions[0].data["right_ee_joint_state"],
        observation.state["right_ee_joint_state"],
    )


def test_an_action_spec_must_carry_one_label_per_joint_channel():
    with pytest.raises(ValueError, match="channel"):
        RoboDojoActionSpec(
            labels=("left_joint1",),
            low=np.zeros(1),
            high=np.ones(1),
            control_hz=25.0,
            docs="short",
        )


def test_the_request_uses_the_live_embodiment_labels_and_goal_turn():
    seen = []
    _policy([_move()], seen=seen).act(_observation())

    assert seen[0]["messages"][1] == {
        "role": "user",
        "content": "Goal: pick up the block",
    }
    text = seen[0]["messages"][2]["content"][0]["text"]
    assert "Instruction: pick up the block" in text
    assert "left_joint1=" in text
    assert "right_gripper=" in text
    assert text.index("left_joint1=") < text.index("right_gripper=")


def test_task_recipe_loads_wiki_description_and_scoring():
    from openrsi.config.prompts.roboprobe import task_recipe

    loaded = task_recipe("cover_blocks")

    assert loaded is not None
    path, text = loaded
    assert path.name == "cover_blocks.md"
    assert "remember the color under each cover" in text
    assert "| 100 |" in text
    assert "red, green, and blue" in text


def test_the_scripted_opponent_tasks_say_when_to_hold_still():
    """These four are lost by moving at the wrong moment, not by bad reaching.

    Three score zero outright for moving while the opposite arm is still
    placing, and the fourth chases a target the belt keeps moving. Waiting is
    not free here: the only tools are a motion and a give-up, so a turn spent
    holding still has to be spent as a zero-distance move, and that is worth
    spelling out where it applies.
    """
    from openrsi.config.prompts.roboprobe import task_recipe

    for task in ("make_kong", "imitate_sorting_sequence", "play_tic_tac_toe"):
        loaded = task_recipe(task)
        assert loaded is not None
        _, text = loaded
        assert "## Notes" in text
        flowed = " ".join(text.split())
        assert "name a dimension at the value it already holds" in flowed

    sorting = task_recipe("imitate_sorting_sequence")
    assert sorting is not None
    flowed = " ".join(sorting[1].split())
    assert "Never give_up on this task" in flowed
    assert "twenty-four seconds" in flowed

    loaded = task_recipe("match_and_pick_from_conveyor")
    assert loaded is not None
    _, text = loaded
    assert "## Notes" in text
    assert "aim at where it will be when the" in " ".join(text.split())


def test_a_recipe_with_notes_says_they_are_not_the_wiki():
    """Provenance is the reader's, not the author's, problem to notice."""
    from openrsi.config.prompts.roboprobe import RECIPE_DIR

    for path in sorted(RECIPE_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if "## Notes" not in text:
            continue
        assert "not from the wiki" in text, path.name


def test_task_recipe_random_variant_uses_the_base_task():
    from openrsi.config.prompts.roboprobe import task_recipe

    loaded = task_recipe("stack_bowls_random")

    assert loaded is not None
    path, text = loaded
    assert path.name == "stack_bowls.md"
    assert "stack all the bowls together" in text.lower()


def test_every_canonical_sim_task_has_a_recipe():
    from openrsi.config.prompts.roboprobe import task_recipe

    tasks = (
        "stack_bowls",
        "push_T",
        "pack_objects_into_box",
        "fold_clothes",
        "hang_mugs",
        "sweep_blocks",
        "pour_liquid_into_cup",
        "make_toast",
        "arrange_largest_number",
        "sort_nesting_dolls_by_size",
        "store_laptop_and_headphones",
        "stack_blocks",
        "cover_blocks",
        "match_and_pick_from_conveyor",
        "swap_blocks",
        "swap_T",
        "press_by_number",
        "imitate_sorting_sequence",
        "fasten_screws",
        "plug_in_charger",
        "insert_tubes",
        "pour_balls_into_vase",
        "play_Xylophone",
        "deposit_coin",
        "insert_key",
        "build_tower",
        "fill_pen_holder",
        "classify_objects",
        "put_bottles_into_dustbin",
        "play_tic_tac_toe",
        "fill_egg_holder",
        "organize_table",
        "make_kong",
        "play_stacking_toy",
        "align_blocks",
        "general_pickup",
        "solve_equation",
        "stack_blocks_by_language",
        "classify_objects_by_language",
        "pick_from_conveyor_by_image",
        "store_tools_in_toolbox",
        "pour_by_language",
    )

    missing = [name for name in tasks if task_recipe(name) is None]
    assert not missing
    assert len(tasks) == 42


def test_task_recipe_unknown_task_returns_none():
    from openrsi.config.prompts.roboprobe import task_recipe

    assert task_recipe("not_a_robodojo_task") is None


def test_task_recipe_rejects_path_traversal():
    from openrsi.config.prompts.roboprobe import task_recipe

    with pytest.raises(ValueError, match="task name"):
        task_recipe("../../etc/passwd")


def test_goal_turn_appends_the_task_recipe_by_default():
    seen = []
    observation = replace(_observation(), extra={"task": "cover_blocks"})
    _policy([_move()], seen=seen).act(observation)

    goal = seen[0]["messages"][1]["content"]
    assert goal.startswith("Goal: pick up the block")
    assert "TASK RECIPE:" in goal
    assert "remember the color under each cover" in goal
    assert "| 100 |" in goal


def test_press_by_number_goal_requires_blue_confirmation_after_each_red_button():
    seen = []
    official = (
        "Press the two red buttons the required number of times according to "
        "the number cards, then press the blue button to confirm."
    )
    observation = replace(
        _observation(),
        instruction=official,
        extra={"task": "press_by_number"},
    )

    _policy([_move()], seen=seen).act(observation)

    goal = seen[0]["messages"][1]["content"]
    assert goal.startswith(f"Goal: {official}")
    assert (
        "After completing each red button, press the blue confirmation button "
        "immediately; do not finish both reds before pressing blue."
    ) in goal


def test_general_pickup_bimanual_goal_requires_two_fisted_press_lift():
    seen = []
    official = "Pick up the object on the table."
    observation = replace(
        _observation(),
        instruction=official,
        extra={"task": "general_pickup"},
    )

    _policy(
        [_move()],
        seen=seen,
        env={"L3_INSPECT_GENERAL_PICKUP_BIMANUAL": "1"},
    ).act(observation)

    goal = seen[0]["messages"][1]["content"]
    assert goal.startswith(f"Goal: {official}")
    assert "Pick with both arms together" in goal
    assert "bimanual press-lift" in goal
    assert "Do not grasp with a single hand." in goal


def test_general_pickup_bimanual_lift_skill_forbids_gripper_jaw_grasp():
    seen = []
    official = "Pick up the <target> by 10 cm."
    observation = replace(
        _observation(),
        instruction=official,
        extra={"task": "general_pickup"},
    )

    policy = _policy(
        [_move()],
        seen=seen,
        env={
            "L3_INSPECT_GENERAL_PICKUP_BIMANUAL_LIFT": "1",
            "L3_INSPECT_ALLOW_DONE": "1",
            "L3_INSPECT_DISABLE_GIVE_UP": "1",
        },
    )
    policy.act(observation)

    goal = seen[0]["messages"][1]["content"]
    assert goal.startswith(f"Goal: {official}")
    assert "both arms" in goal
    assert "do not pick it up by grasping with a gripper jaw" in goal
    assert "gray block" not in goal
    assert "gripper-jaw grasp" in goal
    names = [tool["function"]["name"] for tool in policy._tools]
    assert names == ["move_joints", "done"]


def test_allow_done_accepts_an_explicit_finish():
    seen = []
    policy = _policy(
        [_stop("done", summary="lifted the gray block")],
        seen=seen,
        env={"L3_INSPECT_ALLOW_DONE": "1", "L3_INSPECT_DISABLE_GIVE_UP": "1"},
    )

    chunk = policy.act(_observation())

    assert chunk.actions[0].meta["stop_reason"] == "done"
    assert chunk.actions[0].meta["stop_detail"] == "lifted the gray block"


def test_flip_vision_ud_sends_an_upside_down_jpeg():
    seen = []
    image = np.zeros((32, 32, 3), dtype=np.uint8)
    image[0:4, :, :] = (255, 0, 0)
    image[-4:, :, :] = (0, 0, 255)
    observation = replace(_observation(), images={"head": image})

    _policy(
        [_move()],
        seen=seen,
        env={"L3_INSPECT_FLIP_VISION_UD": "1"},
    ).act(observation)

    parts = seen[0]["messages"][-1]["content"]
    uri = next(part["image_url"]["url"] for part in parts if part.get("type") == "image_url")
    decoded = _decode_jpeg_data_uri_for_test(uri)
    # Upside-down: the blue strip that was at the bottom is now at the top.
    assert int(decoded[:4].mean(axis=(0, 1))[2]) > 180
    assert int(decoded[-4:].mean(axis=(0, 1))[0]) > 180
    assert int(decoded[:4].mean(axis=(0, 1))[0]) < 80
    assert int(decoded[-4:].mean(axis=(0, 1))[2]) < 80


def test_flip_vision_lr_sends_a_left_right_mirrored_jpeg():
    seen = []
    image = np.zeros((32, 32, 3), dtype=np.uint8)
    image[:, 0:4, :] = (255, 0, 0)
    image[:, -4:, :] = (0, 0, 255)
    observation = replace(_observation(), images={"head": image})

    _policy(
        [_move()],
        seen=seen,
        env={"L3_INSPECT_FLIP_VISION_LR": "1"},
    ).act(observation)

    parts = seen[0]["messages"][-1]["content"]
    uri = next(part["image_url"]["url"] for part in parts if part.get("type") == "image_url")
    decoded = _decode_jpeg_data_uri_for_test(uri)
    assert int(decoded[:, :4].mean(axis=(0, 1))[2]) > 180
    assert int(decoded[:, -4:].mean(axis=(0, 1))[0]) > 180
    assert int(decoded[:, :4].mean(axis=(0, 1))[0]) < 80
    assert int(decoded[:, -4:].mean(axis=(0, 1))[2]) < 80


def test_mask_cameras_blacks_out_the_named_view_and_keeps_wrists():
    seen = []
    head = np.full((8, 8, 3), 200, dtype=np.uint8)
    wrist = np.full((8, 8, 3), 50, dtype=np.uint8)
    observation = replace(
        _observation(),
        images={"head": head, "left_wrist": wrist, "right_wrist": wrist.copy()},
    )

    _policy(
        [_move()],
        seen=seen,
        env={"L3_INSPECT_MASK_CAMERAS": "head"},
    ).act(observation)

    parts = seen[0]["messages"][-1]["content"]
    labels = [part.get("text") for part in parts if part.get("type") == "text"]
    assert any("camera 'head'" in (text or "") and "MASKED" in (text or "") for text in labels)
    assert any("camera 'left_wrist'" in (text or "") for text in labels)
    assert not any("MASKED" in (text or "") and "wrist" in (text or "") for text in labels)
    uris = {}
    for index, part in enumerate(parts):
        text = part.get("text") or ""
        if not text.startswith("camera "):
            continue
        nxt = parts[index + 1] if index + 1 < len(parts) else {}
        if nxt.get("type") == "image_url":
            uris[text] = nxt["image_url"]["url"]
    head_uri = next(uri for label, uri in uris.items() if "head" in label)
    wrist_uri = next(uri for label, uri in uris.items() if "left_wrist" in label)
    assert int(_decode_jpeg_data_uri_for_test(head_uri).mean()) < 5
    assert int(_decode_jpeg_data_uri_for_test(wrist_uri).mean()) > 40


def test_press_by_number_recipe_does_not_say_first_blue_press_ends_task():
    from openrsi.config.prompts.roboprobe import task_recipe

    loaded = task_recipe("press_by_number")

    assert loaded is not None
    _, recipe = loaded
    assert "Pressing the blue button ends the task immediately." not in recipe
    assert "left red button" in recipe
    assert "middle red button" in recipe
    assert recipe.count("blue confirmation button") >= 2
    assert "0.5" not in recipe
    assert "0.9" not in recipe
    assert "0.95" not in recipe
    assert "joint ratio" not in recipe.lower()
    assert "z=0.795" not in recipe


def test_press_by_number_recipe_overrides_the_small_correction_advice():
    from openrsi.config.prompts.roboprobe import task_recipe

    loaded = task_recipe("press_by_number")

    assert loaded is not None
    _, recipe = loaded
    # The system prompt sells small corrections. On this task that turns one
    # press into a millimetre hunt; the notes override it and ask for a
    # slightly deeper press without a long plunge under the cap.
    assert "ignore the general advice about small corrections" in recipe
    assert "a little deeper than first contact" in recipe
    assert "Do not hunt in millimetre steps" in recipe
    assert "Touching the button is not enough." not in recipe
    assert "until the cap stops moving" not in recipe
    assert "stroke" not in recipe.lower()
    assert "centimetres below" not in recipe


def test_swap_blocks_recipe_uses_the_same_button_press_advice():
    from openrsi.config.prompts.roboprobe import task_recipe

    loaded = task_recipe("swap_blocks")

    assert loaded is not None
    _, recipe = loaded
    flowed = " ".join(recipe.split())
    assert "ignore the general advice about small corrections" in flowed
    assert "a little deeper than first contact" in flowed
    assert "Do not hunt in millimetre steps" in flowed
    assert "do not press extra times to be sure" in flowed


def test_use_recipe_off_omits_the_task_recipe():
    seen = []
    observation = replace(_observation(), extra={"task": "cover_blocks"})
    _policy(
        [_move()],
        env={"L3_INSPECT_USE_RECIPE": "0"},
        seen=seen,
    ).act(observation)

    assert seen[0]["messages"][1] == {
        "role": "user",
        "content": "Goal: pick up the block",
    }


def test_make_kong_can_inject_head_only_icl_state_and_action(tmp_path):
    import h5py

    image = np.full((4, 5, 3), [17, 83, 149], dtype=np.uint8)
    encoded = io.BytesIO()
    Image.fromarray(image, mode="RGB").save(encoded, format="JPEG")
    path = tmp_path / "make_kong.hdf5"
    with h5py.File(path, "w") as episode:
        episode.attrs["gpt_icl_source_frames"] = np.asarray([42])
        episode.create_dataset("instruction", data="make a kong")
        vision = episode.create_group("vision")
        head = vision.create_group("cam_head")
        raw = encoded.getvalue()
        head.create_dataset("colors", data=np.asarray([raw], dtype=f"S{len(raw)}"))
        state = episode.create_group("state")
        state.create_dataset("left_arm_joint_states", data=np.arange(6).reshape(1, 6))
        state.create_dataset("left_delta_ee_poses", data=np.arange(7).reshape(1, 7))
        action = episode.create_group("action")
        action.create_dataset("left_arm_joint_states", data=np.arange(6, 12).reshape(1, 6))

    seen = []
    observation = replace(_observation(), extra={"task": "make_kong"})
    _policy(
        [_move()],
        env={
            "L3_INSPECT_ICL_ROOT": str(tmp_path),
            "L3_INSPECT_ICL_TASKS": "make_kong",
            "L3_INSPECT_ICL_CAMERA": "cam_head",
        },
        seen=seen,
    ).act(observation)

    messages = seen[0]["messages"]
    demonstration = messages[2]["content"]
    image_parts = [part for part in demonstration if part.get("type") == "image_url"]
    text = "\n".join(part["text"] for part in demonstration if part.get("type") == "text")
    assert len(image_parts) == 1
    assert "IN-CONTEXT DEMONSTRATION" in text
    assert "source frame 42, camera 'cam_head'" in text
    assert "Expert state:" in text
    assert "left_arm_joint_states=[0.000000, 1.000000" in text
    assert "delta_ee_poses" not in text
    assert "Expert action:" in text
    assert "left_arm_joint_states=[6.000000, 7.000000" in text
    assert messages[3]["content"][1]["text"] == "camera 'head' (step 0):"


def test_icl_task_filter_leaves_other_tasks_unchanged(tmp_path):
    seen = []
    observation = replace(_observation(), extra={"task": "deposit_coin"})
    _policy(
        [_move()],
        env={
            "L3_INSPECT_ICL_ROOT": str(tmp_path),
            "L3_INSPECT_ICL_TASKS": "make_kong",
        },
        seen=seen,
    ).act(observation)

    assert len(seen[0]["messages"]) == 3
    assert seen[0]["messages"][2]["content"][1]["text"] == "camera 'head' (step 0):"


def test_text_icl_injects_layout_generic_prose_without_images(tmp_path):
    annotation = {
        "annotation": {
            "descriptions": {
                "with_both_modifiers": (
                    "The left gripper presses downward on the left red button, "
                    "the right gripper presses downward on the blue button."
                )
            }
        }
    }
    (tmp_path / "press_by_number_ep0000000.json").write_text(
        json.dumps(annotation), encoding="utf-8"
    )
    seen = []
    observation = replace(_observation(), extra={"task": "press_by_number"})
    _policy(
        [_move()],
        env={
            "L3_INSPECT_ICL_TEXT_ROOT": str(tmp_path),
            "L3_INSPECT_ICL_TASKS": "press_by_number",
        },
        seen=seen,
    ).act(observation)

    messages = seen[0]["messages"]
    demonstration = messages[2]["content"]
    assert demonstration == [
        {
            "type": "text",
            "text": (
                "IN-CONTEXT DEMONSTRATION\n"
                "Task: press_by_number\n"
                "A layout-generic textual expert demonstration "
                "(no images, no action vectors):\n"
                "The left gripper presses downward on the left red button, "
                "the right gripper presses downward on the blue button."
            ),
        }
    ]
    assert not any(part.get("type") == "image_url" for part in demonstration)
    assert "After completing each red button" in messages[1]["content"]


def test_text_icl_prefers_text_root_over_image_root(tmp_path):
    annotation = {
        "annotation": {
            "descriptions": {"with_both_modifiers": "observe then grasp matching object"}
        }
    }
    (tmp_path / "make_kong_ep0000000.json").write_text(json.dumps(annotation), encoding="utf-8")
    # An image root without a file would fail if the image path were taken.
    seen = []
    observation = replace(_observation(), extra={"task": "make_kong"})
    _policy(
        [_move()],
        env={
            "L3_INSPECT_ICL_TEXT_ROOT": str(tmp_path),
            "L3_INSPECT_ICL_ROOT": str(tmp_path / "missing_images"),
            "L3_INSPECT_ICL_TASKS": "make_kong",
        },
        seen=seen,
    ).act(observation)

    text = seen[0]["messages"][2]["content"][0]["text"]
    assert "observe then grasp matching object" in text
    assert "image_url" not in json.dumps(seen[0]["messages"][2])


def test_every_request_carries_rgb_jpeg_camera_parts():
    seen = []
    _policy([_move()], seen=seen).act(_observation())

    parts = seen[0]["messages"][2]["content"]
    images = [part for part in parts if part.get("type") == "image_url"]
    assert len(images) == 1
    assert images[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert any(part.get("text") == "camera 'head' (step 0):" for part in parts)


def test_depth_off_never_mentions_metric_depth():
    seen = []
    observation = replace(
        _observation(),
        extra={"head_depth": np.full((4, 4), 0.7, dtype=np.float32)},
    )
    _policy([_move()], env={"L3_INSPECT_DEPTH": "off"}, seen=seen).act(observation)

    parts = seen[0]["messages"][2]["content"]
    assert not any("depth" in part.get("text", "").lower() for part in parts)
    assert len([part for part in parts if part.get("type") == "image_url"]) == 1


def test_a_malformed_call_comes_back_as_a_tool_result_for_repair():
    seen = []
    policy = _policy(
        [_move({"not_a_joint": 0.1}), _move({"left_joint1": 0.0})],
        seen=seen,
    )

    chunk = policy.act(_observation())

    assert len(chunk) == 1
    assert policy.calls == 2
    repair = next(message for message in seen[1]["messages"] if message.get("role") == "tool")
    assert "unknown dimension" in repair["content"]
    assistant = next(
        message for message in seen[1]["messages"] if message.get("role") == "assistant"
    )
    assert assistant.get("tool_calls")


def test_invalid_json_appends_the_assistant_tool_call_before_repair():
    broken = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-broken",
                            "type": "function",
                            "function": {
                                "name": "move_joints",
                                "arguments": "{not json",
                            },
                        }
                    ],
                }
            }
        ]
    }
    seen = []
    policy = _policy([broken, _move()], seen=seen)
    policy.act(_observation())
    messages = seen[1]["messages"]
    assert messages[-2]["role"] == "assistant"
    assert messages[-2]["tool_calls"]
    assert messages[-1]["role"] == "tool"


def test_unknown_tool_repair_answers_exactly_one_assistant_tool_call():
    seen = []
    policy = _policy([_unknown_tool(), _move({"left_joint1": 0.0})], seen=seen)

    policy.act(_observation())

    messages = policy._messages
    _assert_tool_calls_are_answered(messages)
    unknown_announcements = [
        message
        for message in messages
        if message.get("role") == "assistant"
        and any(call["id"] == "call-unknown" for call in message.get("tool_calls") or [])
    ]
    assert len(unknown_announcements) == 1
    repair = next(message for message in messages if message.get("role") == "tool")
    assert repair["tool_call_id"] == "call-unknown"
    assert "unknown tool" in repair["content"]


def test_every_repair_path_leaves_the_conversation_in_a_valid_role_order():
    broken = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call-broken",
                            "type": "function",
                            "function": {
                                "name": "move_joints",
                                "arguments": "{not json",
                            },
                        }
                    ],
                }
            }
        ]
    }
    seen = []
    policy = _policy(
        [broken, _unknown_tool(), _move({"left_joint1": 0.0})],
        seen=seen,
    )

    policy.act(_observation())

    _assert_tool_calls_are_answered(policy._messages)
    assert [
        message["tool_call_id"] for message in policy._messages if message.get("role") == "tool"
    ] == [
        "call-broken",
        "call-unknown",
        "call-move",
    ]


def test_clamping_is_reported_back_to_the_model():
    policy = _policy([_move({"left_joint1": 99.0})])
    policy.act(_observation())
    repair = next(message for message in policy._messages if message.get("role") == "tool")
    assert "clamped" in repair["content"].lower()


def test_three_consecutive_tool_failures_raise_capability_failure():
    policy = _policy([_move({"not_a_joint": 0.1}) for _ in range(3)])

    with pytest.raises(CapabilityFailure, match="kept failing"):
        policy.act(_observation())
    assert policy.calls == 3


def test_prose_without_a_tool_call_is_nudged_then_rejected():
    prose = {"choices": [{"message": {"content": "I will move the arm"}}]}
    seen = []
    policy = _policy([prose, prose, prose], seen=seen)

    with pytest.raises(CapabilityFailure, match="no tool call"):
        policy.act(_observation())
    assert "exactly one tool call" in seen[1]["messages"][-1]["content"]


def test_llm_call_budget_forces_give_up():
    policy = _policy([_move()], env={"L3_INSPECT_MAX_LLM_CALLS": "1"})
    observation = _observation(1)

    policy.act(_observation(0))
    chunk = policy.act(observation)

    assert chunk.actions[0].meta.get("stop_reason") == "give_up"
    assert policy.calls == 1
    np.testing.assert_array_equal(
        chunk.actions[0].data["left_ee_joint_state"],
        observation.state["left_ee_joint_state"],
    )


def test_make_kong_can_hold_until_env_step_70_before_the_first_llm_call():
    seen = []
    policy = _policy(
        [_move({})],
        env={
            "L3_INSPECT_DEFER_LLM_UNTIL_ENV_STEP": "70",
            "L3_INSPECT_DEFER_LLM_TASKS": "make_kong",
        },
        seen=seen,
    )

    wait = policy.act(_observation(extra={"task": "make_kong", "env_step": 0}))

    assert len(wait.actions) == 70
    assert wait.meta["trace"]["tool"] == "defer_llm"
    assert policy.calls == 0
    assert seen == []
    for action in wait.actions:
        np.testing.assert_array_equal(
            action.data["left_arm_joint_state"],
            np.zeros(6, dtype=np.float32),
        )

    policy.act(_observation(extra={"task": "make_kong", "env_step": 70}))

    assert policy.calls == 1
    assert len(seen) == 1


def test_imitate_sorting_waits_twenty_four_seconds_and_keeps_sampled_watch_frames():
    """The opposite arm's five placements are the memory the task is testing.

    24 s at 25 Hz is 600 env steps. A single blind chunk would skip those
    frames; sampling every second keeps them in the conversation, protected
    from image-horizon stubbing, and the first LLM call is only after the wait.
    """
    seen = []
    policy = _policy(
        [_move({})],
        env={"L3_INSPECT_KEEP_ALL_IMAGES": "0", "L3_INSPECT_IMAGE_HORIZON": "1"},
        seen=seen,
    )

    first = policy.act(_observation(extra={"task": "imitate_sorting_sequence", "env_step": 0}))
    second = policy.act(_observation(extra={"task": "imitate_sorting_sequence", "env_step": 25}))

    assert len(first.actions) == 25
    assert len(second.actions) == 25
    assert first.meta["trace"]["arguments"]["until_env_step"] == 600
    assert policy.calls == 0
    assert seen == []
    watch = [
        message
        for message in policy._messages
        if message.get("role") == "user"
        and isinstance(message.get("content"), list)
        and str(message["content"][0].get("text", "")).startswith("DEMONSTRATION WATCH FRAME")
    ]
    assert len(watch) == 2

    policy.act(_observation(extra={"task": "imitate_sorting_sequence", "env_step": 600}))

    assert policy.calls == 1
    assert len(seen) == 1
    live = [
        message
        for message in policy._messages
        if message.get("role") == "user"
        and isinstance(message.get("content"), list)
        and not str(message["content"][0].get("text", "")).startswith("DEMONSTRATION WATCH FRAME")
        and any(part.get("type") == "image_url" for part in message["content"])
    ]
    assert watch[0]["content"][0]["text"].startswith("DEMONSTRATION WATCH FRAME")
    assert any(part.get("type") == "image_url" for part in watch[0]["content"])
    assert len(live) == 1


def test_imitate_sorting_defer_turns_off_when_the_env_until_is_zero():
    seen = []
    policy = _policy(
        [_move({})],
        env={"L3_INSPECT_DEFER_LLM_UNTIL_ENV_STEP": "0"},
        seen=seen,
    )

    policy.act(_observation(extra={"task": "imitate_sorting_sequence", "env_step": 0}))

    assert policy.calls == 1
    assert len(seen) == 1


def test_imitate_sorting_random_uses_the_same_twenty_four_second_wait():
    policy = _policy([])

    wait = policy.act(
        _observation(extra={"task": "imitate_sorting_sequence_random", "env_step": 0})
    )

    assert len(wait.actions) == 25
    assert wait.meta["trace"]["arguments"]["until_env_step"] == 600
    assert policy.calls == 0


def test_an_explicit_make_kong_defer_does_not_disable_the_sorting_wait():
    policy = _policy(
        [],
        env={
            "L3_INSPECT_DEFER_LLM_UNTIL_ENV_STEP": "70",
            "L3_INSPECT_DEFER_LLM_TASKS": "make_kong",
        },
    )

    wait = policy.act(_observation(extra={"task": "imitate_sorting_sequence", "env_step": 0}))

    assert wait.meta["trace"]["arguments"]["until_env_step"] == 600
    assert policy.calls == 0


def test_a_hallucinated_done_is_refused_instead_of_ending_the_trial():
    """Declaring the task finished can only ever forfeit, so nothing accepts it.

    RoboDojo ends the episode itself the moment its reward fires, so a run the
    model is still being asked to act in has not met the goal yet. Across 22
    recorded episodes that ended this way, none was scored a success. Dropping
    the tool from the advertised list stops the model choosing it; refusing the
    name here stops a hallucinated one from forfeiting a run anyway.
    """
    policy = _policy(
        [
            _stop("done", summary="grasped", hindsight="the white sphere"),
            _move(),
        ]
    )

    chunk = policy.act(_observation())

    assert chunk.actions[0].meta.get("request_stop") is not True
    results = [m for m in policy._messages if m.get("role") == "tool"]
    assert "unknown tool 'done'" in results[0]["content"]
    _assert_tool_calls_are_answered(policy._messages)


def test_audit_config_records_local_adapter_metadata():
    policy = _policy([])
    policy.prepare(replace(_observation(), extra={"layout_id": 7}))
    config = policy.audit_config()
    assert config["adapter"] == "robodojo-agent-l3-inspect"
    assert config["model"] == DEFAULT_MODEL
    assert config["azure_endpoint"] == DEFAULT_ENDPOINT
    assert config["api_version"] == DEFAULT_API_VERSION
    assert config["embodiment"]["control_hz"] == 25.0
    assert config["scene"]["init_seed"] == 7
    assert config["policy_config"]["depth"] == "off"
    assert config["policy_config"]["keep_all_images"] is True
    assert config["policy_config"]["cache_session_id"]
    assert "inspect_robots" not in json.dumps(config).lower()


def test_audit_config_records_the_planner_hard_deadline():
    policy = _policy([], env={"L3_INSPECT_HARD_TIMEOUT_S": "90"})

    assert policy.audit_config()["policy_config"]["hard_timeout_s"] == 90.0


def test_the_audit_config_records_the_prompt_that_was_sent():
    """A published transcript has to be readable without the code behind it.

    The prompt is assembled in four places and only one of them, the
    embodiment notes, used to reach the record. A reader could see the notes
    but not the sentence framing them, not the recipe the goal turn carried,
    and not the bounds and units the tool description states -- which is most
    of what an experiment about prompting is about.

    Taken from the request rather than regenerated, so the record cannot drift
    from what the model actually received.
    """
    seen = []
    policy = _policy([_move()], seen=seen)

    policy.act(replace(_observation(), extra={"task": "cover_blocks"}))

    prompt = policy.audit_config()["prompt"]
    sent = seen[0]
    assert prompt["system"] == sent["messages"][0]["content"]
    assert prompt["goal"] == sent["messages"][1]["content"]
    assert prompt["tools"] == sent["tools"]
    # Named, so a rename that quietly empties one layer is a failure here.
    assert "Embodiment notes:" in prompt["system"]
    assert "TASK RECIPE:" in prompt["goal"]
    assert "remember the color under each cover" in prompt["goal"]
    assert "Per-dimension bounds:" in prompt["tools"][0]["function"]["description"]


def test_a_planner_name_carries_the_model_and_the_surface_it_answers_on():
    """One word, because the two cannot be chosen independently.

    The surface decides how much of a model an arm gets: on chat/completions
    astra takes no reasoning_effort but "none" once tools are registered. So a
    planner names both, and both planners name the same surface -- otherwise
    an A/B between them is partly an A/B between two call paths.
    """
    from openrsi.config.roboprobe import (
        PLANNERS,
    )

    default = client_config_from_env(_env())
    assert default["planner"] == "astra"
    assert default["model"] == "gpt-6-astra"

    gpt55 = client_config_from_env(_env({"L3_INSPECT_PLANNER": "gpt55"}))
    assert gpt55["model"] == "gpt-5.5-2026-04-24"
    assert gpt55["azure_endpoint"] == default["azure_endpoint"]
    assert gpt55["api_key_env"] == default["api_key_env"]
    assert gpt55["provider"] == "azure"
    assert gpt55["pin_session"] is True

    kimi = client_config_from_env(
        _env(
            {
                "L3_INSPECT_PLANNER": "kimi",
                "L3_INSPECT_BASE_URL": "https://api.moonshot.cn/v1",
            }
        )
    )
    assert kimi["model"] == "kimi-k3"
    assert kimi["azure_endpoint"] == "https://api.moonshot.cn/v1"
    assert kimi["api_key_env"] == "MOONSHOT_API_KEY"
    assert kimi["provider"] == "openai"
    assert kimi["pin_session"] is False
    assert kimi["reasoning_effort"] == "high"
    assert kimi["timeout_s"] == 180.0

    assert set(PLANNERS) == {"astra", "gpt55", "kimi"}
    # astra vs gpt55 is about the model, so those two share the surface.
    aidp = {(name, p.api_style, p.api_version) for name, p in PLANNERS.items() if name != "kimi"}
    assert aidp == {
        ("astra", "responses", "2024-03-01-preview"),
        ("gpt55", "responses", "2024-03-01-preview"),
    }
    assert PLANNERS["kimi"].api_style == "responses"

    # Still overridable one key at a time, which is how a model is tried
    # before it earns a name here.
    tried = client_config_from_env(
        _env({"L3_INSPECT_PLANNER": "gpt55", "L3_INSPECT_API_STYLE": "chat"})
    )
    assert tried["model"] == "gpt-5.5-2026-04-24"
    assert tried["api_style"] == "chat"


def test_an_unknown_planner_stops_the_run_instead_of_silently_using_astra():
    with pytest.raises(InfrastructureFailure, match="L3_INSPECT_PLANNER"):
        _policy([], env={"L3_INSPECT_PLANNER": "gpt7"})


def test_the_audit_config_reports_the_planner_it_actually_ran():
    """A trace read later has no other way to say which model produced it."""
    config = _policy([], env={"L3_INSPECT_PLANNER": "gpt55"}).audit_config()

    assert config["planner"] == "gpt55"
    assert config["model"] == "gpt-5.5-2026-04-24"
    assert config["policy_config"]["api_style"] == "responses"


def test_the_audit_config_says_which_code_produced_the_episode():
    """The commit alone cannot answer it: the runs kept are made on dirty trees.

    So the hash over the adapter sources is the real identity and the commit
    is the pointer a reader follows. The commit is allowed to be absent -- the
    adapter can be run from an export with no .git -- but the hash is not.
    """
    code = _policy([]).audit_config()["code"]

    assert re.fullmatch(r"[0-9a-f]{40}", code["adapter_sha1"])
    assert code["commit"] is None or re.fullmatch(r"[0-9a-f]{40}", code["commit"])


class _FakeEnv:
    """Enough of the RoboDojo env for the L3 inspect loop."""

    step_lim = 20
    task_name = "unit"
    seed = 0
    instruction = "pick up the block"

    def __init__(self, ends_after=2):
        self.take_action_cnt = 0
        self.ends_after = ends_after
        self.actions = []
        self.success = [True]
        self.env_seeds = [7]
        self.obs_manager = SimpleNamespace(collect_depth=False)

    def get_obs(self):
        return {
            "vision": {
                "head": {
                    "color": np.zeros((4, 4, 3), dtype=np.uint8),
                    "depth": np.full((4, 4), 0.7, dtype=np.float32),
                }
            },
            "state": {
                "left_arm_joint_state": np.zeros(6, dtype=np.float32),
                "left_ee_joint_state": np.ones(1, dtype=np.float32),
                "right_arm_joint_state": np.zeros(6, dtype=np.float32),
                "right_ee_joint_state": np.ones(1, dtype=np.float32),
            },
            "instruction": self.instruction,
            "additional_info": {"frequency": 25},
            "data_format_version": "v1.0",
            "env_idx": 0,
        }

    def take_action(self, action):
        self.actions.append(action)
        if isinstance(self.take_action_cnt, list):
            self.take_action_cnt[0] += 1
        else:
            self.take_action_cnt += 1

    def is_episode_end(self):
        used = (
            self.take_action_cnt[0]
            if isinstance(self.take_action_cnt, list)
            else self.take_action_cnt
        )
        return used >= self.ends_after

    def get_running_env_idx_list(self):
        return [0]


def _jpeg_bytes(rgb: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buffer, format="JPEG")
    return buffer.getvalue()


class _EncodedColorEnv(_FakeEnv):
    def __init__(self, color):
        super().__init__()
        self._color = color

    def get_obs(self):
        obs = super().get_obs()
        obs["vision"]["head"]["color"] = self._color
        return obs


def test_infrastructure_failure_is_not_a_plain_exception():
    assert issubclass(InfrastructureFailure, BaseException)
    assert not issubclass(InfrastructureFailure, Exception)
    assert issubclass(CapabilityFailure, Exception)


class _ExplodingInfrastructurePolicy:
    """Policy whose first turn hits an unrecoverable provider failure."""

    def reset(self):
        return None

    def prepare(self, observation):
        return None

    def act(self, observation):
        raise InfrastructureFailure("HTTP 503 service unavailable")

    def confirm_executed(self, played):
        return None

    @property
    def calls(self):
        return 0


def test_policy_records_structured_llm_call_and_move_decision():
    response = _move({"left_joint1": 0.45}, note="approach")
    response.update(
        {
            "id": "chatcmpl-unit",
            "model": "gpt-6-astra-unit",
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 3,
                "total_tokens": 13,
            },
        }
    )
    policy = _policy([response])

    chunk = policy.act(_observation(step=4))

    call = policy.transcript()[0]
    assert call["call_index"] == 1
    assert call["policy_step"] == 4
    assert call["repair_attempt"] == 0
    assert call["accepted"] is True
    assert call["tool"] == "move_joints"
    assert call["arguments"]["targets"] == {"left_joint1": 0.45}
    assert call["usage"]["total_tokens"] == 13
    assert call["tool_result"] == "Accepted."
    assert call["latency_s"] >= 0
    decision = chunk.meta["trace"]
    assert decision["requested_targets"] == {"left_joint1": 0.45}
    assert decision["target"]["left_joint1"] == pytest.approx(0.45)
    assert decision["planned_waypoints"] == 3


def test_policy_records_repair_calls_under_one_policy_step():
    invalid = _unknown_tool()
    policy = _policy([invalid, _move({"right_joint2": 0.2})])

    policy.act(_observation(step=2))

    calls = policy.transcript()
    assert [call["repair_attempt"] for call in calls] == [0, 1]
    assert [call["accepted"] for call in calls] == [False, True]
    assert calls[0]["validation_error"] == "unknown tool 'teleport'"
    assert calls[1]["tool"] == "move_joints"


class _FrameWriter:
    def __init__(self):
        self.n_frames = 0


class _TraceEnv(_FakeEnv):
    def __init__(self, ends_after=99):
        super().__init__(ends_after=ends_after)
        self.video_writers = {
            0: {
                "cam_head": _FrameWriter(),
                "cam_left_wrist": _FrameWriter(),
                "cam_right_wrist": _FrameWriter(),
            }
        }

    def get_obs(self):
        for writer in self.video_writers[0].values():
            writer.n_frames += 1
        observation = super().get_obs()
        image = observation["vision"]["head"]
        observation["vision"] = {
            "cam_head": image,
            "cam_left_wrist": image,
            "cam_right_wrist": image,
        }
        return observation


class _Tensor:
    def __init__(self, array):
        self.array = np.asarray(array)

    def __getitem__(self, item):
        normalized = tuple(
            np.asarray(index) if isinstance(index, list) else index
            for index in (item if isinstance(item, tuple) else (item,))
        )
        return _Tensor(self.array[normalized])

    def detach(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.array


def test_invalid_mount_metadata_is_omitted_instead_of_breaking_policy_startup():
    from openrsi.components.agent.roboprobe.embodiment_docs import (
        ARX_X5_JOINT_DOCS,
        build_arx_x5_docs,
    )

    docs = build_arx_x5_docs({"left": [-0.3, -0.45, 0.765, 0.0, 0.0, 0.0, 0.0]})

    assert docs == ARX_X5_JOINT_DOCS


def test_joint_docs_anchor_the_forward_axis_and_describe_the_folded_zero_pose():
    from openrsi.components.agent.roboprobe.embodiment_docs import (
        ARX_X5_JOINT_DOCS,
    )

    text = " ".join(ARX_X5_JOINT_DOCS.split())

    assert (
        "+x points forward, which is the direction the folded gripper points "
        "at all-zero joints" in text
    )
    assert "Do not assume the outstretched layout of a standard 6-axis arm." in text
    assert "the upper arm lies horizontally backward from the shoulder" in text
    assert "the forearm doubles back forward over it" in text
    assert "about 0.26 m in front of the base and about 0.16 m above it" in text


def _trace_default_expr(script: str) -> str:
    import re

    match = re.search(
        r'export L3_INSPECT_TRACE_DIR="\$\{L3_INSPECT_TRACE_DIR:-([^"]+)\}"',
        script,
    )
    assert match, "expected an L3_INSPECT_TRACE_DIR default expression"
    return match.group(1)


def _inspect_transcript(root, run_id="unit-live", layout=7):
    return Path(root) / run_id / f"layout-{layout}" / "l3_inspect_transcript.json"


def _prior_transcript(
    *,
    turns=1,
    instruction="Push the T-shaped block onto the pad.",
    termination_reason=None,
    official_success=(False,),
):
    """A finished episode's transcript, shaped like the one deploy.py writes."""
    return {
        "schema_version": "l3-inspect-trace/v1",
        "task": "push_T",
        "layout_id": 0,
        "instruction": instruction,
        "termination_reason": termination_reason,
        "official_success": list(official_success),
        "turns": [
            {
                "policy_step": step,
                "observation": {
                    "env_step": step,
                    "state": {"left_joint1": 0.1 * step, "left_gripper": 1.0},
                },
                "llm_calls": [
                    {
                        "tool": "move_joints",
                        "arguments": {"targets": {"left_joint2": 0.3}},
                        "tool_result": "Accepted.",
                        "response": _move({"left_joint2": 0.3}, call_id=f"prior-call-{step}"),
                    }
                ],
            }
            for step in range(turns)
        ],
    }


def _prior_path(tmp_path, transcript):
    path = tmp_path / "prior.json"
    path.write_text(json.dumps(transcript), encoding="utf-8")
    return str(path)


def _replay_env(tmp_path, transcript, **extra):
    return {"L3_INSPECT_PRIOR_TRANSCRIPT": _prior_path(tmp_path, transcript), **extra}


def _first_request(seen):
    return seen[0]["messages"]


def _live_observation_index(messages):
    """The live observation is the only message that carries a camera image."""
    for index, message in enumerate(messages):
        content = message.get("content")
        if isinstance(content, list) and any(part.get("type") == "image_url" for part in content):
            return index
    raise AssertionError("no live observation in the request")


def _image_count(messages):
    return sum(
        1
        for message in messages
        if isinstance(message.get("content"), list)
        for part in message["content"]
        if part.get("type") == "image_url"
    )


def test_a_previous_attempt_is_replayed_ahead_of_the_first_observation(tmp_path):
    seen = []
    policy = _policy(
        [_move({"left_joint1": 0.2})],
        env=_replay_env(tmp_path, _prior_transcript(turns=2)),
        seen=seen,
    )

    policy.act(_observation())

    messages = _first_request(seen)
    replayed = [index for index, message in enumerate(messages) if message["role"] == "tool"]
    assert [messages[index]["tool_call_id"] for index in replayed] == [
        "prior-call-0",
        "prior-call-1",
    ]
    assert max(replayed) < _live_observation_index(messages)


def test_the_replay_tells_the_model_the_scene_was_reset(tmp_path):
    seen = []
    policy = _policy(
        [_move({"left_joint1": 0.2})],
        env=_replay_env(tmp_path, _prior_transcript()),
        seen=seen,
    )

    policy.act(_observation())

    boundary = [
        part["content"]
        for part in _first_request(seen)
        if isinstance(part.get("content"), str) and "RESET" in part["content"]
    ]
    assert boundary, "no message told the model the scene was reset"
    assert "budget" in boundary[0]


def test_the_replay_pairs_every_tool_call_with_its_result(tmp_path):
    seen = []
    policy = _policy(
        [_move({"left_joint1": 0.2})],
        env=_replay_env(tmp_path, _prior_transcript(turns=3)),
        seen=seen,
    )

    policy.act(_observation())

    _assert_tool_calls_are_answered(_first_request(seen))


def test_the_replay_carries_no_images_from_the_previous_attempt(tmp_path):
    seen = []
    policy = _policy(
        [_move({"left_joint1": 0.2})],
        env=_replay_env(tmp_path, _prior_transcript(turns=2)),
        seen=seen,
    )

    policy.act(_observation())

    # The one camera of the fresh observation, and nothing from the replay.
    assert _image_count(_first_request(seen)) == 1


def test_an_operator_note_reaches_the_model(tmp_path):
    seen = []
    policy = _policy(
        [_move({"left_joint1": 0.2})],
        env=_replay_env(
            tmp_path,
            _prior_transcript(),
            L3_INSPECT_PRIOR_NOTE="Lifting the T block off the table fails instantly.",
        ),
        seen=seen,
    )

    policy.act(_observation())

    assert "Lifting the T block" in json.dumps(_first_request(seen))


def test_the_replayed_calls_do_not_spend_the_new_budget(tmp_path):
    policy = _policy(
        [_move({"left_joint1": 0.2})],
        env=_replay_env(tmp_path, _prior_transcript(turns=5)),
    )

    policy.act(_observation())

    assert policy.calls == 1


def test_the_replay_is_recorded_in_the_audit_config(tmp_path):
    path = _prior_path(tmp_path, _prior_transcript())
    policy = _policy([_move({"left_joint1": 0.2})], env={"L3_INSPECT_PRIOR_TRANSCRIPT": path})

    assert policy.audit_config()["prior_transcript"] == path


def test_an_unreadable_prior_transcript_stops_the_run(tmp_path):
    missing = str(tmp_path / "absent.json")
    policy = _policy([_move({"left_joint1": 0.2})], env={"L3_INSPECT_PRIOR_TRANSCRIPT": missing})

    with pytest.raises(InfrastructureFailure) as error:
        policy.act(_observation())

    assert missing in str(error.value)


def test_a_prior_transcript_with_no_turns_stops_the_run(tmp_path):
    policy = _policy(
        [_move({"left_joint1": 0.2})],
        env=_replay_env(tmp_path, _prior_transcript(turns=0)),
    )

    with pytest.raises(InfrastructureFailure):
        policy.act(_observation())


def test_without_a_prior_transcript_the_conversation_is_unchanged(tmp_path):
    seen = []
    policy = _policy([_move({"left_joint1": 0.2})], seen=seen)

    policy.act(_observation())

    roles = [message["role"] for message in _first_request(seen)]
    assert roles == ["system", "user", "user"]
    assert policy.audit_config()["prior_transcript"] is None


def test_policy_requires_an_injected_planner_client():
    with pytest.raises(TypeError, match="client"):
        JointAgentPolicy(action_spec=_spec(), env=_env())
    with pytest.raises(TypeError, match="complete"):
        JointAgentPolicy(action_spec=_spec(), env=_env(), client=object())
