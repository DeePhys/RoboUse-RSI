"""Keep tool permissions attached when a method supplies its own decision algorithm."""


class ConfiguredAgent:
    def __init__(self, agent, policy):
        self.agent, self.policy = agent, policy

    def decide(self, request, **options):
        from robouse_rsi.core.decisions import Decision
        from robouse_rsi.utils.validation.schema import validate_json_result

        decision = self.agent.decide(request, **options)
        if not isinstance(decision, Decision):
            raise TypeError("Configured agent must return Decision")
        if len(decision.calls) > self.policy.max_calls:
            raise ValueError("Configured agent exceeded max_calls")
        if decision.kind in ("result", "finish"):
            if decision.kind == "finish" and not self.policy.allow_finish:
                raise ValueError("Configured agent may not finish this delegation")
            validate_json_result(decision.result, self.policy.result_schema)
        return decision

    def __getattr__(self, name):
        return getattr(self.agent, name)
