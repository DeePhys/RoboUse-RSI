"""Check draft provenance before either code or model output can reach storage."""

import jsonschema

from robouse_rsi.context.protocols.layered_files import LayeredFileProtocol, safe_name
from robouse_rsi.utils.validation.schema import object_schema


def draft_schema():
    leaf = object_schema(
        {"filename": {"type": "string"}, "content": {"type": "string"}}, ("filename", "content")
    )
    return object_schema(
        {"drafts": {"type": "array", "items": leaf, "maxItems": 20}, "summary": {"type": "string"}},
        ("drafts", "summary"),
    )


def validate_drafts(value, *, cell, protocol=None):
    safe_name(cell)
    jsonschema.validate(value, draft_schema())
    protocol = protocol or LayeredFileProtocol()
    seen = set()
    for draft in value["drafts"]:
        name = safe_name(draft["filename"])
        if not name.endswith(".md") or name in seen:
            raise ValueError("Draft filenames must be unique Markdown leaves")
        seen.add(name)
        _, metadata, _ = protocol.draft(name, draft["content"])
        if (
            metadata["evidence"]["cells"] != [cell]
            or metadata["evidence"]["attempts"] != 1
            or metadata["confidence"] != "single-shot"
        ):
            raise ValueError(
                "A new draft must cite only the observed cell, without inflated confidence"
            )
    return value
