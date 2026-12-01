"""Benchmark-protocol conversion followed by provider-independent validation."""

from robouse_rsi.context.memory.ingestion.units import validate_unit


def prepare_interaction(interaction, previous_step, *, protocol, episode_id, unit_id):
    unit, before, after = protocol.decode_interaction(
        interaction, episode_id=episode_id, unit_id=unit_id
    )
    unit = validate_unit(unit)
    if (unit.id, unit.episode_id) != (unit_id, episode_id):
        raise ValueError("benchmark protocol changed the assigned unit identity")
    if unit.start != previous_step:
        raise ValueError("Interaction must continue from the latest observed step")
    return unit, before, after
