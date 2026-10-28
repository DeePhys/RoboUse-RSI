"""Standard input and output contracts for trajectory failure detection."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class FailureDetectionInput:
    task: str
    observation: Mapping[str, Any]
    telemetry: str = ""
    image: bytes | None = None
    history: Sequence[bool] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FailureDetectionOutput:
    failed: bool
    confidence: float
    reason: str
    failure_type: str | None = None
    correction: str | None = None
    source: str = "unknown"
    details: Mapping[str, Any] = field(default_factory=dict)
