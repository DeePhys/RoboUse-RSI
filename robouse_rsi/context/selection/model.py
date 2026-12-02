"""Model-selected history with stable evidence indices and no storage mutations."""

import json

from robouse_rsi.config.prompt_sources import instructions_from_file
from robouse_rsi.context.assembly.evidence import encode_evidence
from robouse_rsi.core.decisions import DecisionInput
from robouse_rsi.utils.validation.schema import validate_json_result


class ModelHistoryContextBuilder:
    def __init__(
        self,
        *,
        memory,
        services,
        role,
        maximum=8,
        retain_latest=True,
        instructions=None,
        instructions_file=None,
    ):
        if type(maximum) is not int or maximum < 1:
            raise ValueError("Context maximum must be positive")
        if type(retain_latest) is not bool:
            raise ValueError("retain_latest must be boolean")
        values = {
            k: v
            for k, v in {
                "instructions": instructions,
                "instructions_file": instructions_file,
            }.items()
            if v is not None
        }
        self.instructions = instructions_from_file(values).get(
            "instructions", "Select history relevant to the current task."
        )
        self.memory, self.client = memory, services.role(role)
        self.maximum, self.retain_latest = maximum, retain_latest

    def build(self, *, observation, capabilities, feedback, trigger):
        history = tuple(self.memory.context(observation))
        if history:
            evidence, images = encode_evidence(
                {
                    "observation": observation,
                    "history": history,
                    "feedback": feedback,
                    "trigger": trigger,
                }
            )
            indices = {
                "type": "array",
                "items": {"type": "integer", "minimum": 0, "maximum": len(history) - 1},
                "uniqueItems": True,
                "maxItems": min(self.maximum, len(history)),
            }
            if self.retain_latest:
                indices.update(contains={"const": len(history) - 1}, minContains=1)
            payload = {
                "prompt": self.instructions
                + "\nReturn history indices to retain, in chronological order. "
                "Use only the supplied evidence; do not rewrite observations. "
                + ("Include the latest history entry. " if self.retain_latest else "")
                + json.dumps(evidence, ensure_ascii=False),
                "images": images,
                "schema": {
                    "type": "object",
                    "properties": {"indices": indices},
                    "required": ["indices"],
                    "additionalProperties": False,
                },
            }
            value = self.client.call(payload, operation="generate")
            selected = validate_json_result(value, payload["schema"])["indices"]
            if selected != sorted(selected):
                raise ValueError("Context selection must preserve chronological order")
            history = tuple(history[index] for index in selected)
        return DecisionInput(observation, history, tuple(capabilities), tuple(feedback), trigger)


# Saved method configurations also reference this factory by its original name.
ModelContext = ModelHistoryContextBuilder
