"""Recognize narrowly defined Codex transport notices, never decide completion."""

import re

_DISCONNECTED = (
    "stream disconnected before completion: websocket closed by server before response.completed"
)
_RECONNECT = re.compile(
    r"Reconnecting\.\.\. ([1-9][0-9]*)/([1-9][0-9]*) \(" + re.escape(_DISCONNECTED) + r"\)"
)
_FALLBACK = "Falling back from WebSockets to HTTPS transport. " + _DISCONNECTED


def is_recoverable_transport_notice(record):
    """Classify known notices; callers must still require a later completed turn.

    Unknown errors, failed turns and tool items are never accepted here. A
    reconnect notification alone is not evidence that a call recovered.
    """
    if record.get("type") == "error":
        message = record.get("message")
        if not isinstance(message, str):
            return False
        match = _RECONNECT.fullmatch(message)
        return bool(match and int(match[1]) <= int(match[2]))
    if record.get("type") == "item.completed":
        item = record.get("item", {})
        return item.get("type") == "error" and item.get("message") == _FALLBACK
    return False
