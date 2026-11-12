"""A model-backed decision component; owns no environment, memory store or credentials."""

import json
from uuid import uuid4

from openrsi.core.decisions import Decision, ToolCall
from openrsi.core.model_input import GenerationInput
from openrsi.memory.context.decision import decision_payload
from openrsi.orchestration.agents.policies import DecisionPolicy


class ModelAgent:
    def __init__(self, service, policy: DecisionPolicy):
        self.service, self.policy = service, policy

    def decide(self, request, **options):
        payload = decision_payload(request, self.policy)
        value = self.service.call(payload, operation="generate", **options)
        import jsonschema

        json.dumps(value, allow_nan=False)
        jsonschema.validate(value, payload["schema"])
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

    def decide(self, payload: GenerationInput, **options):
        import jsonschema

        value = self.service.call(payload, operation="generate", **options)
        json.dumps(value, allow_nan=False)
        jsonschema.validate(value, payload["schema"])
        return Decision("result", result=value)
