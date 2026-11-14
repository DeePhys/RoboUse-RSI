"""Supply current explicit plan state independently of historical context sampling."""

from dataclasses import replace


class PlanningAgent:
    def __init__(self, agent, plans):
        self.agent, self.plans = agent, plans

    def prepare_request(self, request):
        return replace(
            request,
            trigger={
                **request.trigger,
                "plan": self.plans.snapshot(),
                "plan_contract": "Use plan.push for subgoals/recovery branches and plan.resolve with evidence to return to the parent. Plan completion is a model claim, not benchmark success. Imagined outcomes are predictions, never execution evidence.",
            },
        )

    @property
    def policy(self):
        return self.agent.policy

    def decide(self, request, **options):
        return self.agent.decide(self.prepare_request(request), **options)

    def finish_session(self, feedback, *, status):
        finish = getattr(self.agent, "finish_session", None)
        if finish:
            return finish(feedback, status=status)
