"""Check canonical memory retention, exact GAP intervals and immutable ingestion."""

import json
from pathlib import Path

import pytest

from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.context.assembly.strategies import ICLContextStrategy
from robouse_rsi.context.assembly.types import ContextRequest
from robouse_rsi.context.memory.episode import InteractionMemory
from robouse_rsi.core.types import Action, ActionChunk, ExecutionReceipt, Interaction, Observation
from robouse_rsi.methods.robo_icl.memory import (
    AnchoredInteractionMemory,
    AnchoredTrajectoryMemory,
    AnchoredTrajectoryView,
)
from robouse_rsi.orchestration.assembly.pipeline import build_memory

ROOT = Path(__file__).resolve().parents[1]


def wire_items(value):
    return [
        {
            "type": "function_call",
            "name": "act",
            "call_id": str(value),
            "arguments": json.dumps({"value": [value]}),
        },
        {
            "type": "function_call_output",
            "call_id": str(value),
            "output": json.dumps({"executed": True}),
        },
    ]


def observation(step):
    return {"role": "user", "content": [{"type": "input_text", "text": str(step)}]}


def gaps(items):
    return [
        json.loads(
            x["content"][0]["text"]
            .removeprefix("<TRAJECTORY_GAP>")
            .removesuffix("</TRAJECTORY_GAP>")
        )["omitted_action_interval"]
        for x in items
        if x.get("role") == "user" and x["content"][0]["text"].startswith("<TRAJECTORY_GAP>")
    ]


def test_turn12_and_latest_replacement():
    memory = AnchoredTrajectoryMemory(25, retain_latest=True)
    memory.configure(200)
    for start in range(0, 55, 5):
        memory.capture(start, start + 5, wire_items(start))
        if start == 40:
            assert [40, 45] not in gaps(memory.render(observation(0), 45, observation))
        if start == 45:
            assert [40, 45] in gaps(memory.render(observation(0), 50, observation))
    view = memory.render(observation(0), 55, observation)
    assert gaps(view) == [[10, 15], [25, 30], [40, 45]]
    assert [
        int(x["content"][0]["text"])
        for x in view
        if x.get("role") == "user" and not x["content"][0]["text"].startswith("<")
    ] == list(range(0, 56, 5))
    assert len(memory.records()) == 11


def test_merged_gap_archive_and_reset():
    memory = AnchoredTrajectoryMemory(3, retain_latest=True)
    memory.configure(100)
    source = wire_items(1)
    for start in range(0, 25, 5):
        memory.capture(start, start + 5, source)
    source[0]["arguments"] = json.dumps({"value": [9]})
    assert gaps(memory.render(observation(0), 25, observation)) == [[5, 20]]
    assert memory.records()[0].events[0].content.data["arguments"]["value"] == [1]
    memory.records()[0].events[0].content.data["arguments"].clear()
    assert memory.records()[0].events[0].content.data["arguments"]
    with pytest.raises(ValueError):
        memory.capture(20, 25, source)
    with pytest.raises(ValueError):
        memory.configure(200)
    memory.reset(200)
    assert memory.records() == ()
    assert memory.anchors == (0, 66)


def interaction(start, end):
    return Interaction(
        Observation("task", start),
        ActionChunk((Action("arm", "move"),) * 5, execution_note="push"),
        ExecutionReceipt(5, end - start, "completed", final_step=end),
        Observation("task", end),
    )


def test_pipeline_context_partial_execution_and_rejection_tail():
    config = PipelineConfig.load(ROOT / "robouse_rsi/config/profiles/icl_zero_shot.json")
    memory = build_memory(config, maximum=200)
    assert isinstance(memory, InteractionMemory)
    assert isinstance(memory.live.output, AnchoredTrajectoryView)
    memory.append(interaction(0, 5))
    memory.append(interaction(5, 5))
    assert memory.context_items(Observation("task", 5))[-1]["receipt"].executed == 0
    assert memory.live.stats["captured_chunks"] == 1
    memory.append(interaction(5, 7))
    assert len(memory.units()) == 3
    assert memory.units()[1].execution.executed_steps == 0
    assert len(memory.live.output.select(memory.units())[-1].preceding) == 1
    context = ICLContextStrategy().build(
        ContextRequest(
            Observation("task", 7),
            interactions=memory.context(),
            trajectory=memory.context_items(Observation("task", 7)),
        )
    )
    assert context.trajectory[-1]["observation"].step == 7
    assert memory.units()[-1].execution.discarded_steps == 3
    memory.reset()
    assert not memory.records()
    assert memory.context_items(Observation("task", 0)) == (
        {"observation": Observation("task", 0)},
    )


def test_invalid_receipt_does_not_mutate_archive():
    memory = AnchoredInteractionMemory(25, 200)
    entry = interaction(0, 5)
    bad = Interaction(
        entry.observation,
        entry.proposed_action,
        ExecutionReceipt(5, 3, "partial", final_step=5),
        entry.result_observation,
    )
    with pytest.raises(ValueError, match="disagree"):
        memory.append(bad)
    assert not memory.records()


def test_management_does_not_depend_on_protocol_or_policy():
    import ast

    tree = ast.parse((ROOT / "robouse_rsi/context/memory/storage/units.py").read_text())
    imports = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert all(
        not any(
            p in (m or "").split(".")
            for p in ("memory_in", "memory_out", "protocols", "episode", "runtime")
        )
        for m in imports
    )


def test_invalid_ingestion_or_reset_preserves_existing_history():
    memory = AnchoredInteractionMemory(25, 200)
    memory.append(interaction(0, 5))
    before = memory.records(), memory.live.records(), memory.live.anchors
    with pytest.raises(ValueError, match="continue"):
        memory.append(interaction(10, 15))
    with pytest.raises(ValueError, match="maximum"):
        memory.reset(-1)
    assert (memory.records(), memory.live.records(), memory.live.anchors) == before


def test_memory_store_rejects_overlaps_and_changed_retries():
    from dataclasses import replace

    from robouse_rsi.context.memory.storage.units import MemoryStore
    from robouse_rsi.context.protocols.tool_calls import ToolCallProtocol

    store = MemoryStore()
    record = ToolCallProtocol().decode(
        0, 5, wire_items(1), None, episode_id="episode", unit_id="first"
    )
    store.append(record)
    store.append(record)
    assert len(store.records()) == 1
    with pytest.raises(ValueError, match="replaced"):
        store.append(replace(record, events=()))
    overlap = ToolCallProtocol().decode(3, 7, [], None, episode_id="episode", unit_id="second")
    with pytest.raises(ValueError, match="nonoverlapping"):
        store.append(overlap)
    assert store.records() == (record,)
