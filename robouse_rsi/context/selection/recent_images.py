# Adapted from RoboProbe (Apache-2.0); see LICENSE.
"""Apply an image window to message copies, optionally preserving selected turns."""

from __future__ import annotations

from typing import Any


def _compact_message_history_in_place(
    messages: list[dict[str, Any]], *, image_horizon: int, protect
) -> None:
    if image_horizon < 1:
        raise ValueError("image_horizon must be at least 1")
    observation_turns = [
        index
        for index, message in enumerate(messages)
        if message.get("role") == "user"
        and isinstance(message.get("content"), list)
        and (protect is None or not protect(message))
        and any(part.get("type") == "image_url" for part in message["content"])
    ]
    for index in observation_turns[:-image_horizon]:
        content = messages[index].get("content")
        if not isinstance(content, list):
            continue
        stubbed: list[dict[str, Any]] = []
        for part in content:
            if part.get("type") == "image_url":
                stubbed.append(
                    {
                        "type": "text",
                        "text": "[earlier camera image omitted to save context]",
                    }
                )
            else:
                stubbed.append(part)
        messages[index] = {"role": "user", "content": stubbed}


def recent_image_messages(messages, *, image_horizon=None, protect=None):
    """Select model context without deleting source memory or training evidence."""
    from copy import deepcopy

    selected = deepcopy(list(messages))
    if image_horizon is not None:
        _compact_message_history_in_place(selected, image_horizon=image_horizon, protect=protect)
    return selected
