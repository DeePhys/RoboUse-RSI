"""Composable responses to active monitor events."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from robouse_rsi.core.types import (
    ActionChunk,
    Interaction,
    InterventionEvent,
    MonitorResult,
    Observation,
)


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
    event: InterventionEvent | None = None

    def __post_init__(self):
        branches = int(self.action is not None) + int(self.replan) + int(self.terminate)
        if branches > 1 or (branches == 0 and self.status != "continue"):
            raise ValueError("Intervention requires one action, replan, stop, or explicit continue")


class InterventionStrategy(Protocol):
    name: str

    def intervene(self, request: InterventionRequest) -> InterventionDecision | None: ...


class InterventionPipeline:
    def __init__(
        self, strategies: tuple[InterventionStrategy, ...] = (), *, unhandled="stop"
    ) -> None:
        if unhandled not in ("stop", "raise"):
            raise ValueError("Unhandled intervention must stop or raise")
        self.strategies, self.unhandled = strategies, unhandled

    def handle(self, request: InterventionRequest) -> InterventionDecision:
        for strategy in self.strategies:
            decision = strategy.intervene(request)
            if decision is not None:
                if not isinstance(decision, InterventionDecision):
                    raise TypeError(
                        "Intervention strategies must return InterventionDecision or None"
                    )
                return decision
        if self.unhandled == "raise":
            raise RuntimeError(
                f"No intervention handled {request.trigger.recommended_action}: {request.trigger.reason}"
            )
        return InterventionDecision(
            status="unhandled",
            terminate=True,
            event=InterventionEvent(
                "unhandled",
                "stopped",
                {
                    "reason": request.trigger.reason,
                    "recommendation": request.trigger.recommended_action,
                },
            ),
        )
