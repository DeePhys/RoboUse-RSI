"""Contracts for trial executors and multi-episode workflows."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Any, Protocol

from robouse_rsi.core.types import EpisodeResult


@dataclass(frozen=True)
class TrialResult:
    stage: str
    attempt: int
    directory: str
    success: bool | None
    result: Mapping[str, Any]
    status: str = "completed"


class TrialExecutor(Protocol):
    def validate(self, config: Mapping) -> None: ...
    def run(
        self, config: Mapping, directory: Path, *, reset: Mapping, cancel: Event
    ) -> Mapping: ...


class CampaignContext(Protocol):
    stages: tuple[Mapping, ...]

    def cancelled(self) -> bool: ...
    def trial(self, stage: Mapping, attempt: int) -> TrialResult: ...
    def freeze(self, name: str) -> Mapping: ...
    def finish(self) -> Mapping: ...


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
