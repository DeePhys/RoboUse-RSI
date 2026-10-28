"""Episode interaction stores and selection strategies."""

from __future__ import annotations

from typing import Protocol, Sequence

from openrsi.runtime.types import Interaction


class InteractionSelector(Protocol):
    def select(
        self, records: Sequence[Interaction], capacity: int
    ) -> tuple[Interaction, ...]: ...


class RecentInteractionSelector:
    def select(self, records: Sequence[Interaction], capacity: int) -> tuple[Interaction, ...]:
        if capacity <= 0:
            return ()
        return tuple(records[-capacity:])


class AnchoredInteractionSelector:
    """Keep timeline anchors plus the latest complete interaction."""

    def select(self, records: Sequence[Interaction], capacity: int) -> tuple[Interaction, ...]:
        if capacity <= 0 or not records:
            return ()
        if len(records) <= capacity:
            return tuple(records)
        if capacity == 1:
            return (records[-1],)
        last_index = len(records) - 1
        indices = {
            round(slot * last_index / (capacity - 1))
            for slot in range(capacity)
        }
        indices.add(last_index)
        if len(indices) > capacity:
            indices.remove(sorted(indices)[-2])
        return tuple(records[index] for index in sorted(indices))


class EpisodeInteractionMemory:
    def __init__(self, selector: InteractionSelector, capacity: int) -> None:
        if capacity < 0:
            raise ValueError("memory capacity must be nonnegative")
        self.selector = selector
        self.capacity = capacity
        self._records: list[Interaction] = []

    def append(self, interaction: Interaction) -> None:
        self._records.append(interaction)

    def records(self) -> tuple[Interaction, ...]:
        return tuple(self._records)

    def context(self) -> tuple[Interaction, ...]:
        return self.selector.select(self._records, self.capacity)
