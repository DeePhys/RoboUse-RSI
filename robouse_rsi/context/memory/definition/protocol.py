"""Explicit conversion boundaries; unsupported schemas must raise, never disappear."""

from typing import Any, Protocol

from robouse_rsi.context.memory.definition.unit import (
    GapView,
    MemoryUnit,
    ObservationRef,
    TypedContent,
)


class UnsupportedMemoryFormat(ValueError):
    pass


class CaptureProtocol(Protocol):
    name: str

    def observation(self, observation: Any, reference: ObservationRef) -> TypedContent: ...

    def decode(
        self, start: int, end: int, items, summary, *, episode_id: str, unit_id: str
    ) -> MemoryUnit: ...


class ContextProtocol(Protocol):
    name: str

    def encode_unit(self, unit: MemoryUnit) -> list[Any]: ...

    def encode_observation(self, observation: TypedContent) -> Any: ...

    def encode_gap(self, gap: GapView) -> Any: ...


class BenchmarkProtocol(Protocol):
    name: str

    def observation(self, observation: Any) -> TypedContent: ...

    def decode_interaction(
        self, interaction: Any, *, episode_id: str, unit_id: str
    ) -> tuple[MemoryUnit, TypedContent, TypedContent]: ...

    def encode_interaction(
        self, unit: MemoryUnit, before: TypedContent, after: TypedContent
    ) -> Any: ...
