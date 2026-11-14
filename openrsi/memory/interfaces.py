"""Memory and context contracts used by decision runtimes."""

from typing import Protocol

from openrsi.core.decisions import DecisionInput, ToolResult
from openrsi.core.types import Observation


class InteractionMemory(Protocol):
    def append(self, result: ToolResult) -> None: ...
    def context(self, observation: Observation) -> tuple: ...
    def trace(self, call_id: str) -> tuple: ...
    def units(self) -> tuple: ...


class ContextBuilder(Protocol):
    def build(self, *, observation, capabilities, feedback, trigger) -> DecisionInput: ...
