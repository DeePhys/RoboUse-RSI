"""Assemble a decision input without owning the agent or execution loop."""

from copy import deepcopy

from robouse_rsi.context.interfaces import InteractionMemory
from robouse_rsi.core.decisions import DecisionInput


class MemoryContext:
    def __init__(self, memory: InteractionMemory):
        self.memory = memory

    def build(self, *, observation, capabilities, feedback, trigger):
        return DecisionInput(
            observation=observation,
            history=self.memory.context(observation),
            capabilities=tuple(capabilities),
            feedback=tuple(feedback),
            trigger=deepcopy(trigger),
        )
