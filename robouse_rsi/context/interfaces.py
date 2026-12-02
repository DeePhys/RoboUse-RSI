"""Memory and context contracts used by decision runtimes."""

from typing import Protocol

from robouse_rsi.core.decisions import DecisionInput, ToolResult
from robouse_rsi.core.types import Observation


class InteractionMemory(Protocol):
    """Store tool results and expose selected history or a trace for a specific call."""

    def append(self, result: ToolResult) -> None: ...
    def context(self, observation: Observation) -> tuple: ...
    def trace(self, call_id: str) -> tuple: ...
    def units(self) -> tuple: ...


class ContextBuilder(Protocol):
    """Assemble the evidence available to the agent for its next decision."""

    def build(self, *, observation, capabilities, feedback, trigger) -> DecisionInput: ...
