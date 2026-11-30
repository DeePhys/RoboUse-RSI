"""Outer research workflows depend on these contracts, never on a simulator."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Any, Protocol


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
