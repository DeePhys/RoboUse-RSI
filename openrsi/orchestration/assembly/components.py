"""An assembled method contains dependencies, not another execution loop."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from openrsi.core.types import Observation
from openrsi.execution.interfaces import ToolAccess
from openrsi.memory.interfaces import ContextBuilder, InteractionMemory
from openrsi.orchestration.interfaces import Agent, Workflow


@dataclass
class AgentComponents:
    environment: Any
    agent: Agent
    tools: ToolAccess
    memory: InteractionMemory
    workflow: Workflow
    observe: Callable[[], Observation]
    episode_done: Callable[[], bool]
    context_builder: ContextBuilder | None = None
    experience: Any = None
    experience_snapshot: Any = None

    def runner(self, **options):
        from openrsi.execution.tools.access import ToolView
        from openrsi.orchestration.agents.runner import AgentRunner

        tools = self.tools
        policy = getattr(self.agent, "policy", None)
        if policy is not None:
            tools = ToolView(tools, policy.allowed_tools)
        runner = AgentRunner(
            agent=self.agent,
            tools=tools,
            memory=self.memory,
            context_builder=self.context_builder,
            workflow=self.workflow,
            observe=self.observe,
            episode_done=self.episode_done,
            **options,
        )
        runner.experience = self.experience
        runner.experience_snapshot = self.experience_snapshot
        return runner
