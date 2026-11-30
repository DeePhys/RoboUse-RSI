"""Named, schema-checked capabilities. Only runtime receives executable handlers."""

import json
from copy import deepcopy

from robouse_rsi.core.decisions import Capability


class CapabilityRegistry:
    def __init__(self):
        self._entries = {}

    def register(self, spec: Capability, handler):
        import jsonschema

        if not spec.name or spec.name in self._entries:
            raise ValueError(f"Duplicate or empty capability: {spec.name}")
        if spec.effect not in ("read", "motion", "policy") or not callable(handler):
            raise ValueError("Invalid capability effect/handler")
        jsonschema.Draft202012Validator.check_schema(spec.parameters)
        if spec.parameters.get("type") != "object":
            raise ValueError("Capability parameters must be an object")
        self._entries[spec.name] = (deepcopy(spec), handler)

    def specifications(self):
        return tuple(deepcopy(spec) for spec, _ in self._entries.values())

    def resolve(self, call):
        import jsonschema

        if not isinstance(call.id, str) or not call.id:
            raise ValueError("Tool call requires an id")
        if call.name not in self._entries:
            raise ValueError(f"Unknown tool: {call.name}")
        spec, handler = self._entries[call.name]
        json.dumps(call.arguments, allow_nan=False)
        jsonschema.validate(call.arguments, spec.parameters)
        return deepcopy(spec), handler
