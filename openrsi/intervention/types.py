"""Standard contracts shared by planning and simulator interventions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, Sequence


InterventionKind = Literal["replan", "simulation"]


@dataclass(frozen=True)
class InterventionInput:
    kind: InterventionKind
    task: str
    failure_reason: str
    observation: Mapping[str, Any]
    available_actions: Sequence[str] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InterventionOutput:
    accepted: bool
    actions: Sequence[Mapping[str, Any]] = ()
    reason: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)
