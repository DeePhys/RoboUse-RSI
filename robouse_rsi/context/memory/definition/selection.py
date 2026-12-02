"""Selection customizes decision context without changing stored interactions."""

from collections.abc import Sequence
from typing import Protocol

from robouse_rsi.context.memory.definition.unit import ContextView, MemoryUnit


class MemorySelector(Protocol):
    def configure(self, maximum: int | None = None) -> None: ...

    def build(
        self,
        records: Sequence[MemoryUnit],
        current_step: int,
        episode_id: str,
        *,
        start_step: int = 0,
    ) -> ContextView: ...
