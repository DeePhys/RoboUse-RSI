"""Provider-independent decisions and capability execution results."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from robouse_rsi.core.types import Observation


@dataclass(frozen=True)
class Capability:
    name: str
    description: str
    parameters: Mapping[str, Any]
    effect: Literal["read", "motion", "policy"] = "read"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    intent: str = ""


@dataclass(frozen=True)
class Decision:
    kind: Literal["call", "result", "finish"]
    calls: tuple[ToolCall, ...] = ()
    result: Mapping[str, Any] | None = None
    note: str = ""


@dataclass(frozen=True)
class ToolOutcome:
    """Actual execution, never a predicted action count. Trace entries are child actions."""

    status: Literal["completed", "interrupted", "error", "cancelled"]
    executed_steps: int = 0
    data: Mapping[str, Any] = field(default_factory=dict)
    trace: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class ToolResult:
    call: ToolCall
    outcome: ToolOutcome
    before: Observation
    after: Observation


@dataclass(frozen=True)
class DecisionInput:
    observation: Observation
    history: tuple[Mapping[str, Any], ...] = ()
    capabilities: tuple[Capability, ...] = ()
    feedback: tuple[ToolResult, ...] = ()
    trigger: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolExecutionContext:
    call_id: str
    observation: Observation
    cancelled: Callable[[], bool]
    record: Callable[[Mapping[str, Any]], None]
