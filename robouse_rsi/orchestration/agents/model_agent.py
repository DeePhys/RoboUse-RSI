"""A model-backed decision component; owns no environment, memory store or credentials."""

from uuid import uuid4

from robouse_rsi.context.assembly.decision import decision_payload
from robouse_rsi.core.decisions import Decision, ToolCall
from robouse_rsi.core.model_input import GenerationInput
from robouse_rsi.orchestration.agents.policies import DecisionPolicy
from robouse_rsi.runtime.services.generation import generate_structured


class ModelAgent:
    def __init__(self, service, policy: DecisionPolicy):
        self.service, self.policy = service, policy

    def decide(self, request, **options):
        payload = decision_payload(request, self.policy)
        value = generate_structured(self.service, payload, **options)
        if value["kind"] == "call":
            if not value["calls"] or value["result"] is not None:
                raise ValueError("call requires tools and no result")
        elif value["calls"] or not isinstance(value["result"], dict):
            raise ValueError("result/finish requires a result and no tools")
        return Decision(
            value["kind"],
            tuple(
                ToolCall(uuid4().hex, c["name"], c["arguments"], value["note"])
                for c in value["calls"]
            ),
            value["result"],
            value["note"],
        )


class StructuredAgent:
    """Typed result-only decision for existing context builders (screening, judging, etc.)."""

    def __init__(self, service):
        self.service = service

    @property
    def records_calls(self):
        return hasattr(self.service, "runtime")

    def decide(self, payload: GenerationInput, **options):
        value = generate_structured(self.service, payload, **options)
        return Decision("result", result=value)
