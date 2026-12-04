# Based on EMERGE-Policy. See THIRD_PARTY_NOTICES.md#emerge-policy.

"""Verify subgoals using public observations and tool feedback."""

from pathlib import Path

from robouse_rsi.context.assembly.decision import decision_payload
from robouse_rsi.utils.validation.schema import validate_json_result


class SubgoalVerifier:
    """Return evidence; the caller decides when to verify and how to recover."""

    def __init__(self, service, policy):
        self.service = service
        self.policy = policy

    def verify(self, request, **options):
        payload = decision_payload(request, self.policy)
        payload["prompt"] = (
            "Verify the last executed subgoal from current sensor evidence and feedback. "
            "Return passed, failed, or unknown; unknown is not success. Explain visible evidence.\n"
            + payload["prompt"]
        )
        payload["schema"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "verdict": {"enum": ["passed", "failed", "unknown"]},
                "reason": {"type": "string"},
            },
            "required": ["verdict", "reason"],
        }
        if "directory" in options:
            directory = Path(options["directory"])
            options["directory"] = str(directory.with_name(directory.name + "-verification"))
        value = self.service.call(payload, operation="generate", **options)
        return dict(validate_json_result(value, payload["schema"]))
