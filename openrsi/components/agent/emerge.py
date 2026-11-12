"""Mode-specific permissions, progressive tool loading and context maintenance."""

from dataclasses import replace

from openrsi.components.agent.model_agent import ModelAgent
from openrsi.components.context.evidence import encode_evidence


class EmergeAgent:
    def __init__(self, agent, state):
        self.agent, self.state = agent, state

    def decide(self, request, **options):
        state = self.state
        state.fact(
            "robot_state",
            request.observation.robot_state,
            "Current public proprioception",
            request.observation.step,
        )
        history = request.history
        if len(history) > state.compact_after:
            tail = state.history_tail
            old = history[:-tail] if tail else history
            if len(old) > state.archived:
                compact, _ = encode_evidence(old[state.archived :])
                state.archived = len(old)
                state.save("context.compacted", events=compact)
            history = history[-tail:] if tail else ()
        allowed = tuple(
            c.name
            for c in request.capabilities
            if c.name in self.agent.policy.allowed_tools
            and (c.effect == "read" or state.can_execute(c.name))
        )
        policy = replace(self.agent.policy, allowed_tools=allowed)
        request = replace(
            request,
            history=history,
            trigger={
                **request.trigger,
                "emerge": {
                    "mode": state.mode,
                    "steps": state.steps,
                    "active_goal": state.active(),
                    "recovery_stack": state.recovery,
                    "current_facts": state.facts,
                    "capability_summary": [
                        {"name": c.name, "description": c.description, "effect": c.effect}
                        for c in request.capabilities
                    ],
                    "loaded_tool_names": list(state.loaded),
                    "contract": "Create an explicit plan, read chosen tool details with emerge.tool, "
                    "then enter execution mode. Verification owns completion. After failure, "
                    "work on the recovery stack before returning to the parent step. "
                    "On repeated failure revise the pending plan or change recovery branch. "
                    "Preconditions describe observable conditions before the action; completion "
                    "criteria describe the resulting scene. Do not make either depend circularly "
                    "on the verifier's own future verdict or private orchestration events. "
                    "Current facts supersede archived history; predictions are not observations.",
                },
            },
        )
        return ModelAgent(self.agent.service, policy).decide(request, **options)
