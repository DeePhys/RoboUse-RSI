"""Editable prompts and sparse history must reach real inputs without losing evidence."""

import json
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.config.method import prepare_method
from robouse_rsi.context.memory.conversation import ConversationMemory
from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat
from robouse_rsi.context.memory.definition.unit import MemoryEvent, TypedContent
from robouse_rsi.context.memory.trajectory import TrajectoryMemory
from robouse_rsi.context.selection.indices import IndexedTrajectoryView, IndexSelection
from robouse_rsi.methods.catalog import METHODS_ROOT


def test_sparse_chat_keeps_pairs_prefix_and_active_turn_without_deleting_source():
    memory = ConversationMemory([{"role": "system", "content": "system"}])
    for turn in range(4):
        memory.begin_turn()
        memory.append({"role": "user", "content": f"observation {turn}"})
        memory.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": str(turn),
                        "type": "function",
                        "function": {
                            "name": "python",
                            "arguments": json.dumps({"code": "print(1)"}),
                        },
                    }
                ],
            }
        )
        memory.append({"role": "tool", "tool_call_id": str(turn), "content": "stdout: 1"})
    original = memory.messages()
    view = memory.context(IndexSelection(keep=[0], skip=[3], retain_latest=False))
    assert [m["tool_call_id"] for m in view if m["role"] == "tool"] == ["0", "3"]
    assert view[0] == original[0]
    assert '"omitted_turn_indices": [1, 2]' in str(view)
    assert memory.messages() == original and len(memory.store) == 13
    view[0]["content"] = "changed"
    assert memory.messages()[0]["content"] == "system"
    unit = memory.store.records()[0]
    unknown = replace(unit, events=(MemoryEvent("annotation", TypedContent("custom/v1", {})),))
    with pytest.raises(UnsupportedMemoryFormat, match="matching adapter"):
        memory.protocol.encode_unit(unknown)


def test_indices_also_select_executed_trajectory_segments_with_real_gaps():
    from test_trajectory_memory import gaps, observation, wire_items

    memory = TrajectoryMemory(selection=IndexedTrajectoryView(keep=[0], skip=[2]))
    for start in range(4):
        memory.capture(start, start + 1, wire_items(start))
    view = memory.render(observation(0), 4, observation)
    assert gaps(view) == [[1, 3]]
    assert [m["call_id"] for m in view if m.get("type") == "function_call"] == ["0", "3"]
    assert len(memory.records()) == 4


def test_roboprobe_memory_config_changes_actual_client_history():
    from test_roboprobe_joint import _env, _move, _observation, _RecordingClient, _spec

    from robouse_rsi.methods.robo_probe.policy.joint import JointAgentPolicy

    recipe = prepare_method(METHODS_ROOT / "robo_probe/settings.yaml")
    spec = recipe.config["memory_selector"]
    spec["settings"] = {"keep": [0], "retain_latest": True}
    client = _RecordingClient([_move(call_id=str(i)) for i in range(4)])
    policy = JointAgentPolicy(
        action_spec=_spec(),
        client=client,
        env=_env({"ROBOUSE_RSI_MOTION_MEMORY_SELECTOR": json.dumps(spec)}),
    )
    for step in range(4):
        plan = policy.act(_observation(step))
        policy.confirm_executed(len(plan.actions))
    view = policy._messages.context(policy._history_selection)
    assert [m["tool_call_id"] for m in view if m["role"] == "tool"] == ["0", "3"]
    assert len([m for m in policy._messages if m["role"] == "tool"]) == 4
    assert "<MEMORY_GAP>" in str(view)
    request = client.seen[-1]["messages"]
    assert [m["tool_call_id"] for m in request if m["role"] == "tool"] == ["0"]
    assert "<MEMORY_GAP>" in str(request)


def test_code_history_preserves_output_and_images_after_window_trim(tmp_path):
    from robouse_rsi.context.assembly.image_window import Conversation
    from robouse_rsi.execution.code.dialogue.dialogue import _Transcript

    transcript = _Transcript(tmp_path)
    call = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "cell1",
                "type": "function",
                "function": {"name": "python", "arguments": '{"code":"print(1)"}'},
            }
        ],
    }
    transcript.add(call)
    transcript.add({"role": "tool", "tool_call_id": "cell1", "content": "1\n"})
    assert transcript.messages[0] == call
    assert transcript.memory.store.records()[1].events[0].correlation_id == "cell1"
    conversation = Conversation("system", images_max=1, images_low=1)
    for i in range(2):
        picture = conversation.picture(np.zeros((8, 8, 3), dtype=np.uint8), f"frame {i}")
        conversation.user("look", [picture])
    before = conversation.archive.messages()
    conversation.trim()
    assert conversation.dropped == 1
    assert conversation.archive.messages() == before
    assert conversation.wire() != before


def test_prompt_files_resolve_from_installed_package_not_working_directory(tmp_path, monkeypatch):
    from robouse_rsi.config.agent import policy_values
    from robouse_rsi.config.code_policy import CodePolicyConfig
    from robouse_rsi.config.robot_cells import RobotCellsConfig
    from robouse_rsi.execution.code.cells.episode import task_prompt

    monkeypatch.chdir(tmp_path)
    for name in ("embodied_evo", "emerge_policy", "harness_vla"):
        recipe = prepare_method(METHODS_ROOT / name / "settings.yaml")
        values = policy_values(recipe.config["agent"]["policy"])
        assert values["instructions"]
    source = tmp_path / "instructions.md"
    source.write_text("Keep the visible marker in view.")
    config = tmp_path / "native.json"
    config.write_text(json.dumps({"instructions_file": "instructions.md"}))
    assert CodePolicyConfig.load(config).instructions == source.read_text()
    cells = RobotCellsConfig.load(METHODS_ROOT / "hexa_shell/settings.yaml")
    cells = replace(cells, instructions="custom experiment instruction")
    system, task, _ = task_prompt(SimpleNamespace(_task=lambda: "pick"), cells)
    assert system and "custom experiment instruction" in task


def test_spotter_method_prompt_file_reaches_review_input(tmp_path):
    from robouse_rsi.config.context import ReviewPresentation, review_templates
    from robouse_rsi.orchestration.supervision.context import review_payload

    recipe = prepare_method(METHODS_ROOT / "spotter/settings.yaml")
    files = recipe.config["supervision"]["prompt_files"]
    source = tmp_path / "screen.md"
    source.write_text("CUSTOM SCREEN threshold={risk_threshold}")
    files["screen"] = str(source)
    payload = review_payload(
        {"metadata": {}, "images": []},
        [],
        role="screen",
        risk_threshold=7,
        presentation=ReviewPresentation(templates=review_templates(files)),
    )
    assert "CUSTOM SCREEN threshold=7" in payload["prompt"]
    with pytest.raises(ValueError, match="Review prompt"):
        review_templates({"invented_role": str(source)})


@pytest.mark.parametrize(
    ("previous", "current"),
    [
        ("context.working:WorkingContext", "working:WorkingContext"),
        ("context.model:ModelContext", "selection.model:ModelHistoryContextBuilder"),
        ("selection.trajectory:FullTrajectoryView", "selection.trajectory:FullTrajectoryView"),
    ],
)
def test_saved_context_factories_resolve_to_current_implementations(previous, current):
    from robouse_rsi.utils.plugins import load_factory

    assert load_factory("robouse_rsi.memory." + previous) is load_factory(
        "robouse_rsi.context." + current
    )
