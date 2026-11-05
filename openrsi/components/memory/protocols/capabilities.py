"""Tool calls are ordinary MemoryUnits; execution traces remain linked child evidence."""

from copy import deepcopy

from openrsi.components.memory.definition.unit import (
    Execution,
    MemoryEvent,
    MemoryUnit,
    ObservationRef,
    Provenance,
    TypedContent,
)
from openrsi.components.memory.protocols.interaction import (
    observation_resource,
    restore_observation,
)
from openrsi.components.memory.protocols.tool_calls import ToolCallProtocol
from openrsi.core.decisions import ToolResult


class CapabilityProtocol:
    name = "openrsi.capability.v1"

    def decode_interaction(self, interaction, *, episode_id, unit_id):
        if not isinstance(interaction, ToolResult):
            raise TypeError("Expected ToolResult")
        call, outcome = interaction.call, interaction.outcome
        feedback = {
            "status": outcome.status,
            "executed_steps": outcome.executed_steps,
            "data": deepcopy(dict(outcome.data)),
            "trace_ids": [entry["id"] for entry in outcome.trace],
            "trace_entries": len(outcome.trace),
        }
        events = (
            MemoryEvent(
                "proposal",
                TypedContent(
                    "tool.call/v1", {"name": call.name, "arguments": deepcopy(dict(call.arguments))}
                ),
                call.id,
            ),
            MemoryEvent("feedback", TypedContent("tool.result/v1", feedback), call.id),
        )
        unit = MemoryUnit(
            unit_id,
            episode_id,
            ObservationRef(episode_id, interaction.before.step, unit_id + ":before"),
            ObservationRef(episode_id, interaction.after.step, unit_id + ":after"),
            events,
            Execution(
                outcome.executed_steps,
                interrupted=outcome.status != "completed",
                intent=call.intent or call.name,
                reported_fields=("executed_steps", "controller_interrupted", "execution_note"),
                status=outcome.status,
            ),
            Provenance(self.name, source=call.name, attributes={"call_id": call.id}),
        )
        return (
            unit,
            observation_resource(interaction.before),
            observation_resource(interaction.after),
        )

    def encode_unit(self, unit):
        return [
            {
                "kind": event.kind,
                "call_id": event.correlation_id,
                "content": deepcopy(dict(event.content.data)),
            }
            for event in unit.events
        ]

    def encode_observation(self, resource):
        return {"observation": restore_observation(resource)}

    def encode_gap(self, gap):
        return ToolCallProtocol().encode_gap(gap)
