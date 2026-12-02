"""Built-in context strategies."""

from __future__ import annotations

from typing import Protocol

from robouse_rsi.context.assembly.types import ContextRequest, ModelContext


class ContextStrategy(Protocol):
    name: str

    def build(self, request: ContextRequest) -> ModelContext: ...


class DirectContextStrategy:
    name = "direct"

    def build(self, request: ContextRequest) -> ModelContext:
        return ModelContext(
            strategy=self.name,
            instruction=request.observation.instruction,
            observation=request.observation,
            action_schema=request.action_schema,
        )


class ICLContextStrategy:
    """Expose executable demonstrations and selected live interactions uniformly."""

    name = "icl"

    def __init__(
        self,
        *,
        include_monitor_events: bool = False,
        include_intervention_events: bool = False,
    ) -> None:
        self.include_monitor_events = include_monitor_events
        self.include_intervention_events = include_intervention_events

    def build(self, request: ContextRequest) -> ModelContext:
        return ModelContext(
            strategy=self.name,
            instruction=request.observation.instruction,
            observation=request.observation,
            demonstrations=request.demonstrations,
            interactions=request.interactions,
            trajectory=request.trajectory,
            action_schema=request.action_schema,
            metadata={
                "grammar": "observation -> action -> receipt -> observation",
                "include_monitor_events": self.include_monitor_events,
                "include_intervention_events": self.include_intervention_events,
            },
        )
