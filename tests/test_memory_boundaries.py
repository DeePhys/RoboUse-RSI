"""Memory ordering, evidence completeness, scope isolation and workflow boundaries."""

import ast
import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from robouse_rsi.context.memory.definition.query import MemoryEntry, MemoryQuery, MemoryScope
from robouse_rsi.context.memory.definition.unit import TypedContent
from robouse_rsi.context.memory.episode import InteractionMemory
from robouse_rsi.context.protocols.interaction import StructuredContextProtocol
from robouse_rsi.context.retrieval.experience import retrieve
from robouse_rsi.core.types import (
    ActionChunk,
    ExecutionReceipt,
    Interaction,
    InterventionEvent,
    MonitorResult,
    Observation,
)
from robouse_rsi.methods.robo_icl.memory import AnchoredInteractionMemory


def observation(step, value):
    return Observation("task", step, robot_state={"value": value})


def interaction(before, after, **kwargs):
    n = after.step - before.step
    return Interaction(
        before,
        ActionChunk(()),
        ExecutionReceipt(n, n, "completed", final_step=after.step),
        after,
        **kwargs,
    )


@pytest.mark.parametrize("factory", [InteractionMemory, lambda: AnchoredInteractionMemory(4, 20)])
def test_zero_step_changed_snapshot_is_after_feedback_in_both_views(factory):
    memory = factory()
    initial, old, revised, final = (
        observation(0, "initial"),
        observation(1, "old"),
        observation(1, "revised"),
        observation(2, "final"),
    )
    memory.append(interaction(initial, old))
    memory.append(interaction(old, revised))
    memory.append(interaction(revised, final))
    output = memory.context_items(final)
    sequence = [
        ("observe", item["observation"].robot_state["value"])
        if "observation" in item
        else ("receipt", item["receipt"].executed)
        if "receipt" in item
        else ("action",)
        for item in output
    ]
    assert sequence == [
        ("observe", "initial"),
        ("action",),
        ("receipt", 1),
        ("observe", "old"),
        ("action",),
        ("receipt", 0),
        ("observe", "revised"),
        ("action",),
        ("receipt", 1),
        ("observe", "final"),
    ]
    assert memory.records()[0].result_observation == old
    assert len(memory.context()) == 3


def test_all_zero_step_history_and_consecutive_changes_remain_ordered():
    memory = InteractionMemory()
    a, b, c = observation(0, "a"), observation(0, "b"), observation(0, "c")
    memory.append(interaction(a, b))
    memory.append(interaction(b, c))
    output = memory.context_items(c)
    assert [
        item["observation"].robot_state["value"] for item in output if "observation" in item
    ] == ["a", "b", "c"]


def test_events_are_canonical_and_legacy_archives_still_render():
    memory = InteractionMemory()
    monitor = MonitorResult(reason="monitor evidence")
    intervention = InterventionEvent("planner", "replan", {"reason": "intervention evidence"})
    obs = observation(0, "same")
    value = interaction(obs, obs, monitor_events=(monitor,), intervention_events=(intervention,))
    memory.append(value)
    unit = memory.units()[0]
    assert not unit.provenance.attributes
    assert [e.kind for e in unit.events] == ["proposal", "feedback", "annotation", "annotation"]
    output = memory.context_items(obs)
    assert any(item.get("monitor_event") == monitor for item in output)
    assert any(item.get("intervention_event") == intervention for item in output)
    assert memory.records()[0] == value
    legacy = replace(
        unit,
        events=unit.events[:2],
        provenance=replace(
            unit.provenance,
            attributes={
                "monitor_events": [{"reason": "old monitor"}],
                "intervention_events": [{"strategy": "old", "status": "stop", "details": {}}],
            },
        ),
    )
    items = StructuredContextProtocol().encode_unit(legacy)
    assert items[-2]["monitor_event"].reason == "old monitor"
    assert items[-1]["intervention_event"].status == "stop"


def entry(name, *, scope=MemoryScope(), kind="strategy"):
    return MemoryEntry(
        name,
        scope,
        TypedContent(
            "experience/v1",
            {
                "metadata": {
                    "title": "mug grasp " + name,
                    "applies_when": "mug grasp",
                    "symptom": ["grasp"],
                    "kind": kind,
                    "confidence": "verified",
                },
                "body": "**How to apply:**\nGrasp the mug.\n",
            },
        ),
        "test:" + name,
    )


@pytest.mark.parametrize("limit", [0, 1, 2, 4])
def test_global_budget_after_all_ranking_buckets_and_duplicate_removal(limit):
    entries = [entry("a"), entry("b", kind="primitive"), entry("c"), entry("a")]
    query = MemoryQuery("mug grasp", "mug grasp", limit=limit, task_slots=10, primitive_slots=10)
    result = retrieve(entries, query)
    assert len(result.matches) == min(limit, 3)
    assert len({(m.entry.scope, m.entry.id) for m in result.matches}) == len(result.matches)
    if result.matches:
        result.matches[0].entry.content.data["metadata"]["title"] = "modified"
        assert entries[0].content.data["metadata"]["title"] != "modified"


def test_scopes_do_not_leak_between_tasks_or_episodes():
    entries = [
        entry("a", scope=MemoryScope(level, key))
        for level, key in (
            ("global", ""),
            ("task", "pick"),
            ("task", "place"),
            ("task_class", "grasp"),
            ("episode", "current"),
            ("episode", "other"),
        )
    ]
    scopes = (
        MemoryScope(),
        MemoryScope("task", "pick"),
        MemoryScope("task_class", "grasp"),
        MemoryScope("episode", "current"),
    )
    result = retrieve(entries, MemoryQuery("mug grasp", limit=10, task_slots=10, scopes=scopes))
    assert {match.entry.scope for match in result.matches} == set(scopes)
    assert len(retrieve(entries, MemoryQuery("mug grasp")).matches) == 1
    with pytest.raises(ValueError):
        MemoryScope("task")
    with pytest.raises(ValueError):
        MemoryQuery(limit=-1)


def test_scoped_experience_documents_validate_location(tmp_path):
    from memory_fixtures import sample_memory

    from robouse_rsi.context.memory.definition import schema
    from robouse_rsi.context.memory.ingestion.experience import load_experiences

    meta, body = sample_memory()
    meta.update(scope="task", scope_key="pick", related=[])
    folder = tmp_path / "tasks/pick"
    folder.mkdir(parents=True)
    path = folder / (meta["id"] + ".md")
    path.write_text(schema.render(meta, body))
    assert load_experiences(tmp_path)[0].scope == MemoryScope("task", "pick")
    meta["scope_key"] = "other"
    path.write_text(schema.render(meta, body))
    with pytest.raises(schema.SchemaError, match="Scope"):
        load_experiences(tmp_path)


def test_annotation_uses_injected_service_and_never_auto_approves(tmp_path):
    from robouse_rsi.context.memory.ingestion.examples import load_examples
    from robouse_rsi.runtime.datasets.annotation import annotate

    folder = tmp_path / "robotwin/pick/example"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text('{"kind":"repair"}')
    (folder / "exemplar.txt").write_text("[[IMAGE:robotwin/pick/example/frame.png]]\n{NOTE_PASS}")
    service = Mock()
    service.call.return_value = {
        "result": json.dumps(
            {
                "diag_pass": "Normal",
                "note_pass": "Still approaching",
                "note_fault": "Grasp missed",
                "note_after": "Reaching again",
            }
        )
    }
    result = annotate(tmp_path, "robotwin", service)
    assert result[0]["status"] == "pending"
    assert str(folder / "frame.png") in service.call.call_args.args[0].prompt
    assert "{NOTE_PASS}" not in service.call.call_args.args[0].prompt
    assert json.loads((folder / "notes.json").read_text())["approved"] is False
    assert load_examples(tmp_path) == ()
    annotate(tmp_path, "robotwin", service)
    assert service.call.call_count == 1  # no redo
    service.call.return_value = {
        "result": json.dumps(
            {
                "diag_pass": "Normal",
                "note_pass": "Still approaching",
                "note_fault": "Move 5 cm",
                "note_after": "Reaching",
            }
        )
    }
    assert annotate(tmp_path, "robotwin", service, redo=True)[0]["status"] == "rejected"


def test_loaded_examples_render_without_reopening_source_files(tmp_path):
    from robouse_rsi.context.assembly.examples import examples_text
    from robouse_rsi.context.memory.ingestion.examples import load_examples
    from robouse_rsi.context.selection.fewshot_select import pick

    folder = tmp_path / "robotwin/pick/example"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text('{"kind":"repair"}')
    (folder / "notes.json").write_text('{"approved":true,"note_pass":"steady"}')
    source = folder / "exemplar.txt"
    source.write_text("{NOTE_PASS}\n[[IMAGE:robotwin/pick/example/frame.png]]")
    catalog = load_examples(tmp_path)
    source.unlink()
    selected = pick("robotwin", "pick", 1, examples=catalog)
    text = examples_text(selected, family="robotwin", task="pick", bank=tmp_path)
    assert "Commentary: steady" in text and str(folder / "frame.png") in text
    assert pick("robodojo", "pick", 1, examples=catalog) == ()


def test_attempt_log_reader_and_renderer(tmp_path):
    from robouse_rsi.context.assembly.attempts import attempts_text
    from robouse_rsi.orchestration.recovery.execution.attempts import load_attempts

    (tmp_path / "plan_w2_a1_r0.json").write_text('[{"op":"nudge","dxyz":[0,0,0.01]}]')
    (tmp_path / "exec_w2_a1_r0.json").write_text('{"stop_reason":"servo_missed","executed":[]}')
    attempts = load_attempts(tmp_path, 2, 2)
    text = attempts_text(attempts)
    assert "servo_missed" in text and "ATTEMPT 1" in text and "nudge" in text
    assert "simulator rejects" not in text


def test_memory_core_layers_do_not_own_workflows_or_provider_messages():
    root = Path(__file__).resolve().parents[1] / "robouse_rsi/context"
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            assert not any(
                name.startswith(
                    (
                        "subprocess",
                        "robouse_rsi.runtime",
                        "robouse_rsi.cli",
                        "robouse_rsi.integrations",
                        "robouse_rsi.methods",
                        "robouse_rsi.orchestration",
                        "robouse_rsi.execution",
                    )
                )
                for name in names
            ), path
            if "protocols" not in path.parts:
                assert not any(
                    name.startswith(
                        (
                            "robouse_rsi.integrations.benchmarks",
                            "robouse_rsi.robotics.motion",
                            "robouse_rsi.evaluation.detection",
                        )
                    )
                    for name in names
                ), path
            if (
                path.parent.name == "selection"
                and isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
            ):
                assert node.func.id not in ("open", "print"), path
