from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from robouse_rsi.core.types import Observation


@dataclass(frozen=True)
class Capability:
    """Tool signature exposed to the agent. The effect distinguishes reads, motion, and policy calls."""

    name: str
    description: str
    parameters: Mapping[str, Any]
    effect: Literal["read", "motion", "policy"] = "read"


@dataclass(frozen=True)
class ToolCall:
    """A request whose ID links execution feedback to the decision that issued it."""

    id: str
    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    intent: str = ""


@dataclass(frozen=True)
class Decision:
    """One agent turn containing a batch of tool calls or a terminal result."""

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
    """Pair a tool receipt with the observations taken before and after the call."""

    call: ToolCall
    outcome: ToolOutcome
    before: Observation
    after: Observation


@dataclass(frozen=True)
class DecisionInput:
    """The current observation, selected history, available tools, and feedback for one decision."""

    observation: Observation
    history: tuple[Mapping[str, Any], ...] = ()
    capabilities: tuple[Capability, ...] = ()
    feedback: tuple[ToolResult, ...] = ()
    trigger: Mapping[str, Any] = field(default_factory=dict)


class Agent(Protocol):
    """Choose the next tool calls or terminal decision from the current evidence."""

    def decide(self, request: DecisionInput, **options) -> Decision: ...


@dataclass(frozen=True)
class ToolExecutionContext:
    """Callbacks for checking cancellation and recording evidence while a tool call runs."""

    call_id: str
    observation: Observation
    cancelled: Callable[[], bool]
    record: Callable[[Mapping[str, Any]], None]


ToolHandler = Callable[[dict, ToolExecutionContext], ToolOutcome]


class ToolAccess(Protocol):
    """Expose callable tool signatures and resolve a requested call to its validated handler."""

    def specifications(self) -> tuple[Capability, ...]: ...
    def resolve(self, call: ToolCall) -> tuple[Capability, ToolHandler]: ...
