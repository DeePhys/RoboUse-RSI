"""Independent verification of prerequisites, execution and goal completion."""

from robouse_rsi.context.assembly.decision import evidence_payload
from robouse_rsi.core.decisions import DecisionInput
from robouse_rsi.evaluation.verification.prompts import VERIFICATION
from robouse_rsi.utils.validation.schema import validate_json_result


class PlanVerifier:
    def __init__(self, service, *, instructions=VERIFICATION):
        self.service = service
        self.instructions = instructions

    def verify(
        self, stage, observation, goal, *, proposed=None, feedback=None, before=None, **options
    ):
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
        schema = {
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
        payload = evidence_payload(request, self.instructions, schema)
        value = self.service.call(payload, operation="generate", **options)
        return dict(validate_json_result(value, schema))
