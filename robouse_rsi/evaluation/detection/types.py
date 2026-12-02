"""Standard input and output contracts for state and event detection."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class DetectionInput:
    task: str
    observation: Mapping[str, Any]
    telemetry: str = ""
    image: bytes | None = None
    history: Sequence[bool] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DetectionOutput:
    """A finding about a category (e.g. failure, progress, completion), not a control command."""

    detected: bool | None
    confidence: float | None
    reason: str
    category: str = "unknown"
    label: str | None = None
    correction: str | None = None
    source: str = "unknown"
    details: Mapping[str, Any] = field(default_factory=dict)
    status: Literal["ok", "unknown", "error"] = "ok"
    risk: float | None = None

    def __post_init__(self):
        import math

        if self.status not in ("ok", "unknown", "error"):
            raise ValueError("Invalid detection status")
        if self.detected is not None and type(self.detected) is not bool:
            raise ValueError("detected must be a boolean or None")
        if self.status != "ok" and self.detected is not None:
            raise ValueError("Unavailable detection cannot claim a conclusion")
        for name, limit in (("confidence", 1), ("risk", 10)):
            value = getattr(self, name)
            if value is not None and (
                isinstance(value, bool) or not math.isfinite(value) or not 0 <= value <= limit
            ):
                raise ValueError(f"{name} is out of range")
