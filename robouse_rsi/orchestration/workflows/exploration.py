"""Replaceable outer-loop policy; resource ownership remains in runtime."""

from robouse_rsi.orchestration.campaign.contracts import ExplorationContext


class ExplorationWorkflow:
    context_kind = "exploration"

    def __init__(self, attempts=3, stop_on_success=True, reflect=True, publish=True):
        if type(attempts) is not int or attempts < 1:
            raise ValueError("attempts must be positive")
        if any(type(v) is not bool for v in (stop_on_success, reflect, publish)):
            raise ValueError("Exploration switches must be boolean")
        self.attempts, self.stop_on_success = attempts, stop_on_success
        self.reflection, self.publication = reflect, publish

    def run(self, context: ExplorationContext):
        results = []
        for index in range(self.attempts):
            if context.cancelled():
                break
            attempt = context.attempt(index)
            results.append(attempt)
            if context.cancelled():
                break
            if self.reflection:
                context.reflect(attempt)
            if self.publication:
                context.publish(attempt)
            if self.stop_on_success and attempt.verdict.success:
                break
        return context.finish(tuple(results))
