"""Composable responses to active monitor events."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from openrsi.runtime.types import ActionChunk, Interaction, InterventionEvent, MonitorResult, Observation


@dataclass(frozen=True)
class InterventionRequest:
    trigger: MonitorResult
    observation: Observation
    failed_action: ActionChunk | None
    history: tuple[Interaction, ...] = ()
    capabilities: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InterventionDecision:
    status: str
    action: ActionChunk | None = None
    replan: bool = False
    terminate: bool = False
    context_patch: Mapping[str, Any] = field(default_factory=dict)
    benchmark_command: Mapping[str, Any] | None = None
    event: InterventionEvent | None = None


class InterventionStrategy(Protocol):
    name: str

    def intervene(self, request: InterventionRequest) -> InterventionDecision | None: ...


class InterventionPipeline:
    def __init__(self, strategies: tuple[InterventionStrategy, ...] = ()) -> None:
        self.strategies = strategies

    def handle(self, request: InterventionRequest) -> InterventionDecision:
        for strategy in self.strategies:
            decision = strategy.intervene(request)
            if decision is not None:
                return decision
        return InterventionDecision(
            status="unhandled",
            terminate=request.trigger.recommended_action == "terminate",
        )
