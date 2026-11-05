# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""RoboProbe history retention preserves demonstrations and watch frames."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from openrsi.components.memory.memory_in.motion_demonstrations import _ICL_MESSAGE_PREFIX
from openrsi.config.motion_planning import _WATCH_MESSAGE_PREFIX


def _is_protected_history_turn(message: Mapping[str, Any]) -> bool:
    content = message.get("content")
    if not isinstance(content, list) or not content:
        return False
    first = content[0]
    if not isinstance(first, Mapping):
        return False
    text = str(first.get("text") or "")
    return text.startswith(_ICL_MESSAGE_PREFIX) or text.startswith(_WATCH_MESSAGE_PREFIX)


def _compact_message_history_in_place(
    messages: list[dict[str, Any]], *, image_horizon: int
) -> None:
    if image_horizon < 1:
        raise ValueError("image_horizon must be at least 1")
    observation_turns = [
        index
        for index, message in enumerate(messages)
        if message.get("role") == "user"
        and isinstance(message.get("content"), list)
        and not _is_protected_history_turn(message)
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


def recent_image_messages(messages, *, image_horizon=None):
    """Select model context without deleting source memory or training evidence."""
    from copy import deepcopy

    selected = deepcopy(list(messages))
    if image_horizon is not None:
        _compact_message_history_in_place(selected, image_horizon=image_horizon)
    return selected
