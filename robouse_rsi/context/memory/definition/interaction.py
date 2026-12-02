"""Interaction memory contract; runtime owns the shared observation/action types."""

from collections.abc import Sequence
from typing import Protocol

from robouse_rsi.core.types import Interaction


class InteractionSelector(Protocol):
    def select(self, records: Sequence[Interaction], capacity: int) -> tuple[Interaction, ...]: ...


__all__ = ["Interaction", "InteractionSelector"]
