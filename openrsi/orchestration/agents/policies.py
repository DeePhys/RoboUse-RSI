"""Role configuration, independent of model names and robot implementations."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class DecisionPolicy:
    instructions: str
    allowed_tools: tuple[str, ...] = ()
    max_calls: int = 1
    allow_finish: bool = True
    result_schema: Mapping[str, Any] = field(
        default_factory=lambda: {
            "type": "object",
            "additionalProperties": False,
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
        }
    )

    def __post_init__(self):
        validate_decision_policy(
            {
                "instructions": self.instructions,
                "allowed_tools": self.allowed_tools,
                "max_calls": self.max_calls,
                "allow_finish": self.allow_finish,
                "result_schema": self.result_schema,
            }
        )


def validate_decision_policy(settings):
    """Validate a mapping without constructing a running component."""
    import jsonschema

    if set(settings) - {
        "instructions",
        "allowed_tools",
        "max_calls",
        "allow_finish",
        "result_schema",
    }:
        raise ValueError("Unknown decision policy settings")
    if "instructions" not in settings:
        raise ValueError("instructions are required")
    max_calls = settings.get("max_calls", 1)
    allowed = settings.get("allowed_tools", ())
    if type(max_calls) is not int or max_calls < 1:
        raise ValueError("max_calls must be positive")
    if len(set(allowed)) != len(allowed):
        raise ValueError("allowed_tools must be unique")
    if "result_schema" in settings:
        schema = settings["result_schema"]
        jsonschema.Draft202012Validator.check_schema(schema)
        if schema.get("type") != "object":
            raise ValueError("result_schema must describe an object")
