"""Add plan context while retaining the selected agent and its session lifecycle."""

from copy import copy
from dataclasses import replace

from robouse_rsi.context.assembly.evidence import encode_evidence
from robouse_rsi.orchestration.agents.native_tools import NativeToolAgent


class PlannedAgent:
    def __init__(self, agent, state, settings, tools):
        self.agent, self.state, self.settings = agent, state, settings
        self.tools = tools

    @property
    def policy(self):
        return self.agent.policy

    def decide(self, request, **options):
        state = self.state
        state.fact(
            "robot_state",
            request.observation.robot_state,
            "Current public proprioception",
            request.observation.step,
        )
        history = request.history
        if state.compact_after is not None and len(history) > state.compact_after:
            tail = state.history_tail
            old = history[:-tail] if tail else history
            if len(old) > state.archived:
                compact, _ = encode_evidence(old[state.archived :])
                state.archived = len(old)
                state.save("context.compacted", events=compact)
            history = history[-tail:] if tail else ()
        native = isinstance(self.agent, NativeToolAgent)
        # Native sessions publish their tool catalog once. Runtime guards enforce
        # permissions on every call, and receipts carry the latest plan state.
        agent = self.agent if native else copy(self.agent)
        if not native:
            allowed = tuple(
                c.name
                for c in request.capabilities
                if c.name in agent.policy.allowed_tools
                and (c.effect == "read" or state.can_execute(c.name))
            )
            agent.policy = replace(agent.policy, allowed_tools=allowed)
        request = replace(
            request,
            history=history,
            trigger={**request.trigger, self.settings["record_name"]: self.context()},
        )
        return agent.decide(request, **options)

    def context(self):
        names = self.settings["tool_names"]
        state = self.state
        return {
            **state.view(),
            "active_goal": state.active(),
            "current_facts": state.facts,
            "capability_summary": [
                {"name": c.name, "description": c.description, "effect": c.effect}
                for c in self.tools.specifications()
            ],
            "loaded_tool_names": list(state.loaded),
            "contract": (
                f"Create an explicit plan with {names['create']}; "
                + (
                    f"read selected tools using {names['tool']}; "
                    if state.require_tool_read
                    else ""
                )
                + f"enter execution with {names['mode']}. Verification owns completion. "
                "Resolve recovery branches before returning to the parent step. "
                "Current facts supersede archived history; predictions are not observations. "
                "Preconditions and completion criteria must describe observable scene conditions, "
                "not the verifier's future verdict. Experience memory tools remain available."
            ),
        }

    def finish_session(self, feedback, *, status):
        finish = getattr(self.agent, "finish_session", None)
        if finish is not None:
            finish(feedback, status=status)
