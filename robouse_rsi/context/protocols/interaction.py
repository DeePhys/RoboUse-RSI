from copy import deepcopy
from dataclasses import asdict

from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat
from robouse_rsi.context.memory.definition.unit import (
    Execution,
    MemoryEvent,
    MemoryUnit,
    ObservationRef,
    Provenance,
    TypedContent,
)
from robouse_rsi.context.protocols.tool_calls import ToolCallProtocol
from robouse_rsi.core.types import (
    Action,
    ActionChunk,
    ControllerEvent,
    ExecutionReceipt,
    Interaction,
    InterventionEvent,
    MonitorResult,
    Observation,
)


def observation_resource(observation):
    return TypedContent("observation/v1", asdict(observation))


def restore_observation(resource):
    if resource.schema != "observation/v1":
        raise UnsupportedMemoryFormat(f"Unsupported observation schema: {resource.schema}")
    data = resource.data
    # Old observations stored raw environment_state. Never restore it into public evidence.
    return Observation(
        instruction=data["instruction"],
        step=data["step"],
        images=deepcopy(data["images"]),
        robot_state=deepcopy(data["robot_state"]),
        episode_step_limit=data.get("episode_step_limit"),
    )


class RoboUseRSIInteractionProtocol:
    name = "robouse_rsi.interaction.v1"

    def observation(self, observation):
        return observation_resource(observation)

    def decode_interaction(self, interaction, *, episode_id, unit_id):
        if not isinstance(interaction, Interaction):
            raise UnsupportedMemoryFormat("Expected RoboUse-RSI Interaction")
        start, end = interaction.observation.step, interaction.result_observation.step
        receipt = interaction.receipt
        if receipt.final_step != end:
            raise ValueError("Receipt and observed execution interval disagree")
        events = (
            MemoryEvent(
                "proposal",
                TypedContent("robouse_rsi.action_chunk/v1", asdict(interaction.proposed_action)),
                unit_id,
            ),
            MemoryEvent(
                "feedback",
                TypedContent("robouse_rsi.execution_receipt/v1", asdict(receipt)),
                unit_id,
            ),
        )
        events += tuple(
            MemoryEvent("annotation", TypedContent(schema, asdict(event)), unit_id)
            for schema, values in (
                ("robouse_rsi.monitor_event/v1", interaction.monitor_events),
                (
                    "robouse_rsi.orchestration.recovery.planning_event/v1",
                    interaction.intervention_events,
                ),
            )
            for event in values
        )
        execution = Execution(
            receipt.executed,
            receipt.requested,
            receipt.requested - receipt.executed,
            bool(receipt.controller_events),
            interaction.proposed_action.execution_note,
            (
                "executed_steps",
                "predicted_steps",
                "discarded_prediction_steps",
                "execution_note",
                "controller_interrupted",
            ),
            status=receipt.status,
        )
        unit = MemoryUnit(
            unit_id,
            episode_id,
            ObservationRef(episode_id, start, unit_id + ":before"),
            ObservationRef(episode_id, end, unit_id + ":after"),
            events,
            execution,
            Provenance(self.name, source=interaction.provenance),
        )
        return (
            unit,
            observation_resource(interaction.observation),
            observation_resource(interaction.result_observation),
        )

    def encode_interaction(self, unit, before, after):
        items = StructuredContextProtocol().encode_unit(unit)
        actions = [item["action"] for item in items if "action" in item]
        receipts = [item["receipt"] for item in items if "receipt" in item]
        if len(actions) != 1 or len(receipts) != 1:
            raise UnsupportedMemoryFormat(
                "Interaction requires one action and one execution receipt"
            )
        attributes = unit.provenance.attributes
        monitor_events = tuple(item["monitor_event"] for item in items if "monitor_event" in item)
        if not monitor_events:
            monitor_events = tuple(
                MonitorResult(**event) for event in attributes.get("monitor_events", ())
            )
        intervention_events = tuple(
            item["intervention_event"] for item in items if "intervention_event" in item
        )
        if not intervention_events:
            intervention_events = tuple(
                InterventionEvent(**event) for event in attributes.get("intervention_events", ())
            )
        return Interaction(
            restore_observation(before),
            actions[0],
            receipts[0],
            restore_observation(after),
            monitor_events,
            intervention_events,
            unit.provenance.source,
        )


class StructuredContextProtocol:
    """RoboUse-RSI ModelContext representation; not a provider API message format."""

    name = "robouse_rsi.memory.context.v1"

    def encode_unit(self, unit):
        items = []
        for event in unit.events:
            data = deepcopy(dict(event.content.data))
            if event.content.schema == "robouse_rsi.action_chunk/v1":
                data["actions"] = tuple(Action(**action) for action in data["actions"])
                items.append({"action": ActionChunk(**data)})
            elif event.content.schema == "robouse_rsi.execution_receipt/v1":
                data["controller_events"] = tuple(
                    ControllerEvent(**event) for event in data["controller_events"]
                )
                items.append({"receipt": ExecutionReceipt(**data)})
            elif event.content.schema == "robouse_rsi.monitor_event/v1":
                items.append({"monitor_event": MonitorResult(**data)})
            elif event.content.schema == "robouse_rsi.orchestration.recovery.planning_event/v1":
                items.append({"intervention_event": InterventionEvent(**data)})
            else:
                raise UnsupportedMemoryFormat(f"{self.name} cannot encode {event.content.schema}")
        # Support archives written before events became canonical annotations.
        for name, cls in (("monitor", MonitorResult), ("intervention", InterventionEvent)):
            if not any(name + "_event" in item for item in items):
                items.extend(
                    {name + "_event": cls(**data)}
                    for data in unit.provenance.attributes.get(name + "_events", ())
                )
        return items

    def encode_observation(self, observation):
        return {"observation": restore_observation(observation)}

    def encode_gap(self, gap):
        return ToolCallProtocol().encode_gap(gap)
