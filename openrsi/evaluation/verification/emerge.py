"""Independent, tool-free EMERGE prerequisite/monitor/goal delegates."""

from openrsi.core.decisions import DecisionInput
from openrsi.memory.context.decision import decision_payload
from openrsi.orchestration.agents.model_agent import StructuredAgent
from openrsi.orchestration.agents.policies import DecisionPolicy


class EmergeVerifier:
    def __init__(self, service):
        self.agent = StructuredAgent(service)

    def verify(
        self, stage, observation, goal, *, proposed=None, feedback=None, before=None, **options
    ):
        policy = DecisionPolicy(
            "You are an independent verification specialist. You have no tools and no main-agent history. "
            "For pre: check the stated preconditions of the proposed operation. For during: report "
            "execution deviations relative to the proposed command, never design repair actions. "
            "An incomplete end-goal alone is not an execution anomaly during an otherwise correct command. "
            "For post: check the active goal's "
            "completion criteria. Return unknown when evidence is insufficient. A successful tool "
            "receipt alone does not prove that the goal was achieved. Describe public evidence, "
            "observed changes and reasons; do not infer hidden object truth."
        )
        request = DecisionInput(
            observation,
            trigger={
                "stage": stage,
                "active_goal": goal,
                "proposed": proposed,
                "public_feedback": feedback,
                "before_observation": before,
            },
        )
        payload = decision_payload(request, policy)
        payload["schema"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "verdict": {"enum": ["passed", "failed", "unknown"]},
                "reason": {"type": "string"},
                "evidence": {"type": "array", "items": {"type": "string"}},
                "changes": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["verdict", "reason", "evidence", "changes"],
        }
        return dict(self.agent.decide(payload, **options).result)
