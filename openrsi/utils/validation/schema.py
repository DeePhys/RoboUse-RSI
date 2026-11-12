"""Shared JSON object-schema constructor."""


def object_schema(properties, required=()):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(required),
    }
