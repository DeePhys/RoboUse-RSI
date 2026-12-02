"""Sequential decisions with optional plan checks and recovery control."""

from robouse_rsi.core.workflows import AgentContext, AgentRunResult


class AgentWorkflow:
    context_kind = "agent"

    def __init__(self, *, control=None):
        # The assembly layer interprets these settings and injects the controller.
        self.control_settings = control
        self.controller = None

    def bind_controller(self, controller):
        self.controller = controller

    def run(self, context: AgentContext) -> AgentRunResult:
        controller = self.controller
        if self.control_settings is not None and controller is None:
            raise RuntimeError("Plan control must be assembled before running the workflow")
        if controller is not None:
            controller.reset()
        while True:
            if controller is not None and controller.failures > controller.max_recoveries:
                return context.finish("recovery_budget")
            decision = context.decide()
            if isinstance(decision, AgentRunResult):
                return decision
            result = context.execute(decision)
            if result is not None:
                return result
