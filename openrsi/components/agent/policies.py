"""Role configuration, independent of model names and robot implementations."""

from dataclasses import dataclass, field
from typing import Any, Mapping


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
        import jsonschema

        if type(self.max_calls) is not int or self.max_calls < 1:
            raise ValueError("max_calls must be positive")
        if len(set(self.allowed_tools)) != len(self.allowed_tools):
            raise ValueError("allowed_tools must be unique")
        jsonschema.Draft202012Validator.check_schema(self.result_schema)
        if self.result_schema.get("type") != "object":
            raise ValueError("result_schema must describe an object")
