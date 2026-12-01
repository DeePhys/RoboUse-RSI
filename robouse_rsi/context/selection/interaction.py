"""Selection policies for episode interaction context."""

from collections.abc import Sequence

from robouse_rsi.context.memory.definition.interaction import Interaction


class RecentInteractionSelector:
    def select(self, records: Sequence[Interaction], capacity: int) -> tuple[Interaction, ...]:
        if capacity <= 0:
            return ()
        return tuple(records[-capacity:])


class UniformInteractionSelector:
    """Sample uniformly over the currently available history; positions move as it grows."""

    def select(self, records: Sequence[Interaction], capacity: int) -> tuple[Interaction, ...]:
        if capacity <= 0 or not records:
            return ()
        if len(records) <= capacity:
            return tuple(records)
        if capacity == 1:
            return (records[-1],)
        last_index = len(records) - 1
        indices = {round(slot * last_index / (capacity - 1)) for slot in range(capacity)}
        indices.add(last_index)
        if len(indices) > capacity:
            indices.remove(sorted(indices)[-2])
        return tuple(records[index] for index in sorted(indices))
