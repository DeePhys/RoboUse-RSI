"""A finite program-driven agent, useful for deterministic controls and baselines."""

from copy import deepcopy
from uuid import uuid4

from robouse_rsi.core.decisions import Decision, ToolCall


class ScriptedAgent:
    def __init__(self, *, services, tools, policy, steps):
        if not isinstance(steps, list):
            raise ValueError("steps must be a list of tool requests")
        self.steps = deepcopy(steps)
        self.index = 0
        for step in self.steps:
            if not isinstance(step, dict) or set(step) != {"tool", "arguments"}:
                raise ValueError("Each scripted step needs tool and arguments")
            if step["tool"] not in policy.allowed_tools:
                raise ValueError("Scripted step names a tool outside the agent's permissions")
            tools.resolve(ToolCall("validation", step["tool"], step["arguments"]))

    def decide(self, request, **options):
        if self.index == len(self.steps):
            return Decision(
                "finish", result={"message": "Program completed; task success is unevaluated."}
            )
        step = self.steps[self.index]
        self.index += 1
        return Decision("call", (ToolCall(uuid4().hex, step["tool"], deepcopy(step["arguments"])),))
