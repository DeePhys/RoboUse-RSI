"""Contracts for repeated attempts and evidence-backed experience updates."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from robouse_rsi.core.types import EpisodeResult


@dataclass(frozen=True)
class AttemptResult:
    index: int
    cell: str
    directory: str
    verdict: EpisodeResult
    agent_status: str


class ExplorationContext(Protocol):
    def cancelled(self) -> bool: ...
    def attempt(self, index: int) -> AttemptResult: ...
    def reflect(self, attempt: AttemptResult) -> Mapping: ...
    def publish(self, attempt: AttemptResult) -> Mapping: ...
    def finish(self, attempts: tuple[AttemptResult, ...]) -> Mapping: ...
