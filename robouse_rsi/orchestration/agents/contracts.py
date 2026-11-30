"""One decision interface; execution and transport stay outside agents."""

from typing import Protocol

from robouse_rsi.core.decisions import Capability, Decision, DecisionInput, ToolCall


class Agent(Protocol):
    def decide(self, request: DecisionInput, **options) -> Decision: ...


__all__ = ["Agent", "Capability", "Decision", "DecisionInput", "ToolCall"]
