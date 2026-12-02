"""Model input for a post-hoc review of saved, observable trajectory evidence."""

import json

from robouse_rsi.core.model_input import GenerationInput


def audit_payload(observations) -> GenerationInput:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "assessment": {
                "type": "string",
                "enum": ["likely_failure", "likely_success", "uncertain"],
            },
            "evidence": {"type": "array", "items": {"type": "string"}},
            "missed_risks": {"type": "string"},
            "suggested_changes": {"type": "string"},
        },
        "required": ["assessment", "evidence", "missed_risks", "suggested_changes"],
    }
    return {
        "schema": schema,
        "images": [o["image"] for o in observations],
        "prompt": (
            "Post-hoc visual audit of a completed robot trajectory. No new action can execute. "
            "Assess whether measured behavior follows the actual task instruction, including the chosen "
            "object and mode of manipulation. Do not infer success from a plausible grasp when the task "
            "requires something else. Hidden object coordinates and benchmark success predicates are not "
            "provided. Distinguish visible evidence from uncertainty. Propose generic screening improvements. "
            "Opening 0 is closed, 1 is open. Chronological observations:\n"
            + json.dumps(observations)
        ),
    }
