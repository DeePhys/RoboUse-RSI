"""Decode captured feedback under an explicit protocol, then validate the unit."""

from robouse_rsi.context.memory.ingestion.units import validate_unit


def prepare_record(start, end, items, summary=None, *, protocol, episode_id, unit_id):
    if type(start) is not int or type(end) is not int or not 0 <= start <= end:
        raise ValueError("capture bounds must be nonnegative ordered integers")
    unit = validate_unit(
        protocol.decode(start, end, items, summary, episode_id=episode_id, unit_id=unit_id)
    )
    if (unit.id, unit.episode_id, unit.start, unit.end) != (unit_id, episode_id, start, end):
        raise ValueError("capture protocol changed the assigned unit identity or interval")
    return unit
