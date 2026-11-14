"""JSON schema construction and validation without service or runtime dependencies."""


def object_schema(properties, required=()):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(required),
    }


def validate_json_result(value, schema):
    """Reject non-JSON values and validate a result without owning its producer."""
    import json

    import jsonschema

    json.dumps(value, allow_nan=False)
    jsonschema.validate(value, schema)
    return value
