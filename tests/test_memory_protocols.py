"""Protocol replacement must not change storage, selection, or execution meaning."""

from dataclasses import replace

import pytest

from openrsi.components.memory.definition.protocol import UnsupportedMemoryFormat
from openrsi.components.memory.definition.unit import ContextView, GapView, MemoryUnit, TypedContent
from openrsi.components.memory.episode import AnchoredInteractionMemory
from openrsi.components.memory.memory_out.units import encode_context
from openrsi.components.memory.protocols.interaction import (
    OpenRSIInteractionProtocol,
    StructuredContextProtocol,
)
from openrsi.components.memory.protocols.tool_calls import ToolCallProtocol
from openrsi.components.memory.trajectory import AnchoredTrajectoryMemory
from openrsi.config.pipeline import PipelineConfig
from openrsi.core.types import Action, ActionChunk, ExecutionReceipt, Interaction, Observation
from openrsi.runtime.assembly.pipeline import build_memory


def interaction(start, end, *, before=None, after=None):
    return Interaction(
        before or Observation("move", start),
        ActionChunk(
            (Action("arm", "delta", {"value": [0.01, 0, 0]}),) * 5, execution_note="advance"
        ),
        ExecutionReceipt(
            5, end - start, "partial" if end - start < 5 else "completed", final_step=end
        ),
        after or Observation("move", end),
    )


class DictionaryBenchmarkProtocol(OpenRSIInteractionProtocol):
    """Test adapter for a second external envelope; not a simulator integration."""

    name = "test.dictionary-benchmark.v1"

    def decode_interaction(self, value, **identity):
        unit, before, after = super().decode_interaction(
            interaction(value["from"], value["to"]), **identity
        )
        return replace(unit, provenance=replace(unit.provenance, protocol=self.name)), before, after


class TextContextProtocol:
    """Test target that renders semantic events without tool-call envelopes."""

    name = "test.text-context.v1"

    def encode_unit(self, unit):
        return [
            {"text": f"Executed {unit.execution.executed_steps}; intent={unit.execution.intent}"}
        ]

    def encode_observation(self, resource):
        return {"text": f"Observed step {resource.data['step']}"}

    def encode_gap(self, gap):
        return {"text": f"Omitted {gap.start}..{gap.end}"}


def test_two_benchmark_envelopes_share_one_memory_unit_contract():
    native = AnchoredInteractionMemory(25, 200)
    other = AnchoredInteractionMemory(25, 200, benchmark_protocol=DictionaryBenchmarkProtocol())
    native.append(interaction(0, 5))
    other.append({"from": 0, "to": 5})
    assert type(native.units()[0]) is type(other.units()[0]) is MemoryUnit
    assert [e.content for e in native.units()[0].events] == [
        e.content for e in other.units()[0].events
    ]
    assert native.context_items(Observation("move", 5)) == other.context_items(
        Observation("move", 5)
    )


def test_same_archive_supports_two_output_protocols_without_reselection():
    memory = AnchoredInteractionMemory(25, 200)
    for start in range(0, 55, 5):
        memory.append(interaction(start, start + 5))
    before = memory.units()
    view = memory.context_view(Observation("move", 55))
    assert isinstance(view, ContextView)
    assert [(x.start, x.end) for x in view.entries if isinstance(x, GapView)] == [
        (10, 15),
        (25, 30),
        (40, 45),
    ]
    structured, structured_frontier = encode_context(
        view, StructuredContextProtocol(), memory.store.observation
    )
    text, text_frontier = encode_context(view, TextContextProtocol(), memory.store.observation)
    assert any("Omitted 10..15" == x["text"] for x in text)
    assert any("action" in x for x in structured)
    assert structured_frontier > text_frontier  # one target uses two messages per unit
    assert memory.units() == before
    assert all(not hasattr(unit, "retained") for unit in before)


def test_configuration_injects_conversion_protocols():
    config = PipelineConfig.load("openrsi/config/profiles/icl_zero_shot.json")
    memory = build_memory(
        config,
        maximum=200,
        benchmark_protocol=DictionaryBenchmarkProtocol(),
        context_protocol=TextContextProtocol(),
    )
    memory.append({"from": 0, "to": 5})
    assert memory.context_items(Observation("move", 5)) == (
        {"text": "Observed step 0"},
        {"text": "Executed 5; intent=advance"},
        {"text": "Observed step 5"},
    )


def test_zero_step_feedback_is_a_unit_and_does_not_overwrite_prior_observation():
    memory = AnchoredInteractionMemory(25, 200)
    before = Observation("move", 0, robot_state={"x": 0})
    after = Observation("move", 5, robot_state={"x": 1})
    memory.append(interaction(0, 5, before=before, after=after))
    original = memory.records()[0]
    changed = Observation("move", 5, robot_state={"x": 2})
    memory.append(interaction(5, 5, before=after, after=changed))
    assert memory.records()[0] == original
    assert memory.records()[1].result_observation.robot_state == {"x": 2}
    assert memory.units()[1].execution.executed_steps == 0
    assert memory.live.stats["captured_chunks"] == 1
    output = memory.context_items(changed)
    assert output[-2]["receipt"].executed == 0
    assert output[-1]["observation"].robot_state == {"x": 2}
    memory.append(interaction(5, 7, before=changed))
    view = memory.context_items(Observation("move", 7))
    assert [x["receipt"].executed for x in view if "receipt" in x] == [5, 0, 2]


def test_unknown_wire_format_and_target_schema_fail_without_mutating_history():
    wire = AnchoredTrajectoryMemory(25, retain_latest=True)
    with pytest.raises(UnsupportedMemoryFormat):
        wire.capture(0, 5, [{"type": "unknown-provider-item"}])
    assert not wire.records()
    memory = AnchoredInteractionMemory(25, 200)
    memory.append(interaction(0, 5))
    before = memory.units()
    with pytest.raises(UnsupportedMemoryFormat):
        ToolCallProtocol().encode_unit(before[0])
    assert memory.units() == before


def test_conversion_normalizes_json_and_preserves_image_presentation():
    protocol = ToolCallProtocol()
    wire = [
        {"type": "function_call", "name": "act", "call_id": "c", "arguments": '{"actions":[1,2]}'},
        {"type": "function_call_output", "call_id": "c", "output": '{"executed_steps":2}'},
    ]
    unit = protocol.decode(0, 2, wire, {"executed_steps": 2}, episode_id="e", unit_id="u")
    assert unit.events[0].content.data["arguments"] == {"actions": [1, 2]}
    assert "type" not in unit.events[0].content.data
    assert "arguments" not in unit.events[1].content.data
    assert protocol.encode_unit(unit)[0]["arguments"] == '{"actions": [1, 2]}'
    raw = {
        "role": "user",
        "content": [
            {"type": "input_text", "text": '{"observation_step":0,"robot_state":{"x":1}}'},
            {
                "type": "input_image",
                "image_url": "data:image/jpeg;base64,AA==",
                "detail": "original",
            },
            {"type": "input_text", "text": "end observation"},
        ],
    }
    resource = protocol.observation(raw, unit.observation_before)
    assert resource.schema == "observation/v1"
    assert resource.data["robot_state"] == {"x": 1}
    assert protocol.encode_observation(resource) == raw
    with pytest.raises(UnsupportedMemoryFormat):
        protocol.encode_observation(TypedContent("unsupported/v1", {}))


def test_store_copies_units_and_observation_resources():
    memory = AnchoredInteractionMemory(25, 200)
    image = [[1, 2]]
    obs = Observation("move", 0, images={"camera": image})
    memory.append(interaction(0, 5, before=obs))
    image[0][0] = 9
    unit = memory.units()[0]
    unit.events[0].content.data["actions"][0]["parameters"]["value"][0] = 9
    assert memory.records()[0].observation.images["camera"] == [[1, 2]]
    assert memory.records()[0].proposed_action.actions[0].parameters["value"][0] == 0.01


def test_bad_protocol_cannot_replace_episode_identity():
    class BadProtocol(OpenRSIInteractionProtocol):
        def decode_interaction(self, item, **identity):
            unit, before, after = super().decode_interaction(item, **identity)
            return replace(unit, id="other"), before, after

    memory = AnchoredInteractionMemory(25, 200, benchmark_protocol=BadProtocol())
    with pytest.raises(ValueError, match="identity"):
        memory.append(interaction(0, 5))
    assert not memory.units()
