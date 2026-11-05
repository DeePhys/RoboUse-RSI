"""Sequential decisions over any registered read, motion or policy capability."""

from openrsi.core.workflows import AgentContext, AgentRunResult


class AgentWorkflow:
    context_kind = "agent"

    def run(self, context: AgentContext) -> AgentRunResult:
        while True:
            decision = context.decide()
            if isinstance(decision, AgentRunResult):
                return decision
            result = context.execute(decision)
            if result is not None:
                return result
