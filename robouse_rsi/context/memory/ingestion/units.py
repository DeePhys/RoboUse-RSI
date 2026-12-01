"""Validate stable units after protocol decoding, before any store mutation."""

from copy import deepcopy

from robouse_rsi.context.memory.definition.unit import MemoryUnit


def validate_unit(unit: MemoryUnit) -> MemoryUnit:
    if not isinstance(unit, MemoryUnit):
        raise TypeError("conversion protocol must return MemoryUnit")
    if type(unit.schema_version) is not int or unit.schema_version != 1:
        raise ValueError("unsupported MemoryUnit schema version")
    if not unit.id or not unit.episode_id:
        raise ValueError("unit and episode IDs are required")
    if any(
        ref.episode_id != unit.episode_id
        for ref in (unit.observation_before, unit.observation_after)
    ):
        raise ValueError("observation references must belong to the unit episode")
    if type(unit.start) is not int or type(unit.end) is not int or not 0 <= unit.start <= unit.end:
        raise ValueError("unit interval must be nonnegative and ordered")
    execution = unit.execution
    if (
        type(execution.executed_steps) is not int
        or execution.executed_steps != unit.end - unit.start
    ):
        raise ValueError("execution and observation interval disagree")
    if execution.predicted_steps is not None:
        if (
            type(execution.predicted_steps) is not int
            or execution.predicted_steps < execution.executed_steps
        ):
            raise ValueError("predicted steps cannot be less than executed steps")
        if (
            execution.discarded_steps is not None
            and execution.discarded_steps != execution.predicted_steps - execution.executed_steps
        ):
            raise ValueError("discarded step count disagrees with execution")
    for event in unit.events:
        if event.kind not in ("proposal", "feedback", "annotation") or not event.content.schema:
            raise ValueError("memory events require a supported kind and a schema")
    return deepcopy(unit)
