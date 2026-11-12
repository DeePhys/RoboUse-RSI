"""A short perception report from measured masks and public camera observations."""

from openrsi.core.decisions import DecisionInput
from openrsi.memory.context.decision import decision_payload
from openrsi.orchestration.agents.model_agent import StructuredAgent
from openrsi.orchestration.agents.policies import DecisionPolicy


class EmergePerception:
    def __init__(self, service):
        self.agent = StructuredAgent(service)

    def summarize(self, observation, measurements, **options):
        policy = DecisionPolicy(
            "You are an independent perception specialist. You have no main-agent history. "
            "Use the supplied RGB and actual segmentation/geometry measurements to summarize "
            "objects, relationships and a relevant task region. Cite measurement query IDs. "
            "Keep image-relative and world-relative relationships distinct; label uncertainty, "
            "missing detections or missing geometry. Do not invent coordinates or propose actions."
        )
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
