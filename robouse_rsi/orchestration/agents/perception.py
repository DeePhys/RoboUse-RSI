"""A short perception report from measured masks and public camera observations."""

from robouse_rsi.context.assembly.decision import decision_payload
from robouse_rsi.core.decisions import DecisionInput
from robouse_rsi.orchestration.agents.model_agent import StructuredAgent
from robouse_rsi.orchestration.agents.policies import DecisionPolicy
from robouse_rsi.orchestration.planning.prompts import PERCEPTION


class PerceptionAgent:
    def __init__(self, service, *, instructions=PERCEPTION):
        self.agent = StructuredAgent(service)
        self.instructions = instructions

    def summarize(self, observation, measurements, **options):
        policy = DecisionPolicy(self.instructions)
        request = DecisionInput(observation, trigger={"measurements": measurements})
        payload = decision_payload(request, policy)
        payload["schema"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "objects": {"type": "array", "items": {"type": "string"}},
                "relations": {"type": "array", "items": {"type": "string"}},
                "task_region": {"type": "string"},
                "uncertainty": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["objects", "relations", "task_region", "uncertainty"],
        }
        return dict(self.agent.decide(payload, **options).result)
