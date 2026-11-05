"""Readable names for known model request/response envelopes, never tool arguments."""


def conversation_fields(value, direction):
    """Return a shallow view and reversible key aliases; preserve unknown shapes."""
    if not isinstance(value, dict):
        return value, {}
    old, new = ("input", "messages") if direction == "input" else ("output", "items")
    if old not in value or new in value:
        return value, {}
    content = value[old]
    message_items = isinstance(content, list) and all(
        isinstance(item, dict) and ("role" in item or "type" in item) for item in content
    )
    markers = (
        {"instructions", "model", "tools", "reasoning"}
        if direction == "input"
        else {"id", "status", "usage"}
    )
    if not message_items and not (markers & value.keys()):
        return value, {}
    return {new if key == old else key: child for key, child in value.items()}, {new: old}


def restore_conversation_fields(value, aliases):
    if not isinstance(value, dict) or not isinstance(aliases, dict):
        raise ValueError("Invalid conversation field aliases")
    if any(
        (source, target) not in {("messages", "input"), ("items", "output")}
        or source not in value
        or target in value
        for source, target in aliases.items()
    ):
        raise ValueError("Invalid conversation field aliases")
    return {aliases.get(key, key): child for key, child in value.items()}
