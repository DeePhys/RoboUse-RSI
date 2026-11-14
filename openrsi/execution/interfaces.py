"""Tool access is independent of the caller and the implementation of a capability."""

from collections.abc import Callable
from typing import Protocol

from openrsi.core.decisions import Capability, ToolCall, ToolExecutionContext, ToolOutcome

ToolHandler = Callable[[dict, ToolExecutionContext], ToolOutcome]


class ToolAccess(Protocol):
    def specifications(self) -> tuple[Capability, ...]: ...
    def resolve(self, call: ToolCall) -> tuple[Capability, ToolHandler]: ...
