"""Translate optional JSON fields at the strict structured-output boundary.

https://developers.openai.com/api/docs/guides/structured-outputs
The internal capability schema retains ordinary optional-field semantics.
"""

from copy import deepcopy

import jsonschema


def strict_schema(schema):
    node = deepcopy(schema)
    if not isinstance(node, dict):
        return node
    for keyword in ("$defs", "definitions"):
        if keyword in node:
            node[keyword] = {key: strict_schema(value) for key, value in node[keyword].items()}
    for keyword in ("anyOf", "oneOf"):
        if keyword in node:
            node[keyword] = [strict_schema(value) for value in node[keyword]]
    if "items" in node:
        node["items"] = strict_schema(node["items"])
    if node.get("type") == "object" or "properties" in node:
        if node.get("additionalProperties", False) is not False:
            raise ValueError("Strict structured output cannot encode open-ended object properties")
        required = set(node.get("required", []))
        properties = {}
        for key, value in node.get("properties", {}).items():
            converted = strict_schema(value)
            if key not in required:
                converted = {"anyOf": [converted, {"type": "null"}]}
            properties[key] = converted
        node.update(properties=properties, required=list(properties), additionalProperties=False)
    return node


def decode_strict(value, schema, *, root=None):
    root = schema if root is None else root
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/"):
            raise ValueError("Only local schema references are supported")
        target = root
        for part in ref[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        return decode_strict(value, target, root=root)
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            for candidate in schema[keyword]:
                converted = decode_strict(value, candidate, root=root)
                try:
                    jsonschema.Draft202012Validator(
                        {**candidate, "$defs": root.get("$defs", {})}
                    ).validate(converted)
                except jsonschema.ValidationError:
                    continue
                return converted
            raise ValueError("Structured output does not match a union branch")
    if isinstance(value, dict) and (schema.get("type") == "object" or "properties" in schema):
        result = {}
        required = set(schema.get("required", []))
        for key, item in value.items():
            property_schema = schema.get("properties", {}).get(key, {})
            if (
                item is None
                and key not in required
                and not jsonschema.Draft202012Validator(property_schema).is_valid(None)
            ):
                continue
            result[key] = decode_strict(item, property_schema, root=root)
        return result
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [decode_strict(item, schema["items"], root=root) for item in value]
    return deepcopy(value)
