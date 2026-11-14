"""Assemble a decision input without owning the agent or execution loop."""

from copy import deepcopy

from openrsi.core.decisions import DecisionInput
from openrsi.memory.interfaces import InteractionMemory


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
