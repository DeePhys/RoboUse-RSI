"""Encode a selected context via an explicit protocol and observation resolver."""

from robouse_rsi.context.memory.definition.unit import GapView, ObservationView, UnitView


def encode_context(view, protocol, resolve_observation):
    result = []
    stable_length = 0
    last_observation = None
    for index, entry in enumerate(view.entries, 1):
        if isinstance(entry, ObservationView):
            observation = resolve_observation(entry.reference)
            # Keyed snapshots are authoritative. Suppress only equal observations;
            # a new value at the same simulator step must remain after its feedback.
            try:
                unchanged = bool(observation == last_observation)
            except (ValueError, TypeError):
                unchanged = False
            if not unchanged:
                result.append(protocol.encode_observation(observation))
            last_observation = observation
        elif isinstance(entry, UnitView):
            result.extend(protocol.encode_unit(entry.unit))
        elif isinstance(entry, GapView):
            result.append(protocol.encode_gap(entry))
        else:
            raise TypeError(f"Unknown context entry: {type(entry).__name__}")
        if index == view.stable_entries:
            stable_length = len(result)
    return result, stable_length
