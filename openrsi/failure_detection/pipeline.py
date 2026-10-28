"""Composable monitoring pipeline independent of benchmark implementations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from openrsi.runtime.types import ActionChunk, Interaction, MonitorResult, Observation


MonitorMode = Literal["off", "passive", "active"]


@dataclass(frozen=True)
class MonitorInput:
    phase: str
    observation: Observation
    proposed_action: ActionChunk | None = None
    interaction: Interaction | None = None
    history: tuple[Interaction, ...] = ()


class MonitorStrategy(Protocol):
    name: str

    def evaluate(self, request: MonitorInput) -> MonitorResult: ...


class MonitorPipeline:
    def __init__(self, mode: MonitorMode = "off", strategies: tuple[MonitorStrategy, ...] = ()):
        if mode not in ("off", "passive", "active"):
            raise ValueError("monitor mode must be off, passive or active")
        self.mode = mode
        self.strategies = strategies

    def evaluate(self, request: MonitorInput) -> tuple[MonitorResult, ...]:
        if self.mode == "off":
            return ()
        return tuple(strategy.evaluate(request) for strategy in self.strategies)

    def actionable(self, results: tuple[MonitorResult, ...]) -> MonitorResult | None:
        if self.mode != "active":
            return None
        priority = {"continue": 0, "interrupt": 1, "replan": 2, "recover": 3, "terminate": 4}
        candidates = [result for result in results if result.recommended_action != "continue"]
        return max(candidates, key=lambda result: priority.get(result.recommended_action, 0), default=None)
