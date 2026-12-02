"""Stable internal memory contract; no LLM message or benchmark runtime types."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class TypedContent:
    schema: str
    data: Mapping[str, Any]


@dataclass(frozen=True)
class ObservationRef:
    episode_id: str
    step: int
    key: str = ""


@dataclass(frozen=True)
class MemoryEvent:
    kind: Literal["proposal", "feedback", "annotation"]
    content: TypedContent
    correlation_id: str = ""


@dataclass(frozen=True)
class Execution:
    executed_steps: int
    predicted_steps: int | None = None
    discarded_steps: int | None = None
    interrupted: bool = False
    intent: str = ""
    reported_fields: tuple[str, ...] | None = None
    attributes: Mapping[str, Any] = field(default_factory=dict)
    status: str = "observed"


@dataclass(frozen=True)
class Provenance:
    protocol: str
    version: int = 1
    source: str = ""
    attributes: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MemoryUnit:
    id: str
    episode_id: str
    observation_before: ObservationRef
    observation_after: ObservationRef
    events: tuple[MemoryEvent, ...]
    execution: Execution
    provenance: Provenance
    schema_version: int = 1

    @property
    def start(self):
        return self.observation_before.step

    @property
    def end(self):
        return self.observation_after.step

    @property
    def proposed_action(self):
        return tuple(event for event in self.events if event.kind == "proposal")


@dataclass(frozen=True)
class ObservationView:
    reference: ObservationRef


@dataclass(frozen=True)
class UnitView:
    unit: MemoryUnit


@dataclass(frozen=True)
class GapView:
    start: int
    end: int
    chunks: tuple[Mapping[str, Any], ...]
    source: str = "LIVE"


@dataclass(frozen=True)
class ContextView:
    entries: tuple[ObservationView | UnitView | GapView, ...]
    stable_entries: int


@dataclass(frozen=True)
class SelectedSegment:
    unit: MemoryUnit
    preceding: tuple[MemoryUnit, ...]
    retained: bool
