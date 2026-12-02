"""Contracts implemented by execution components and used by runners."""

from collections.abc import Callable
from typing import Protocol, TypeVar

from robouse_rsi.core.decisions import Capability, ToolCall, ToolExecutionContext, ToolOutcome

ToolHandler = Callable[[dict, ToolExecutionContext], ToolOutcome]


class ToolAccess(Protocol):
    """Expose callable tool signatures and resolve a requested call to its validated handler."""

    def specifications(self) -> tuple[Capability, ...]: ...
    def resolve(self, call: ToolCall) -> tuple[Capability, ToolHandler]: ...


Proposal = TypeVar("Proposal")


class ChunkExecution(Protocol[Proposal]):
    """The component owns the proposal format and benchmark-specific finalization."""

    def start(self) -> None: ...
    def ended(self) -> bool: ...
    def propose(self, turn: int) -> Proposal: ...
    def execute(self, chunk: Proposal) -> None: ...
    def finish(self, turns: int, *, budget_exhausted: bool): ...
