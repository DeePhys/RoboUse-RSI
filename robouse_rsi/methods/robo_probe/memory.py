# Image retention policy adapted from RoboProbe (Apache-2.0); see LICENSE.
"""RoboProbe history selection. Override select_indices() to change retained turns."""

from collections.abc import Mapping
from typing import Any

from robouse_rsi.config.motion_planning import _WATCH_MESSAGE_PREFIX
from robouse_rsi.context.memory.ingestion.motion_demonstrations import _ICL_MESSAGE_PREFIX
from robouse_rsi.context.selection.indices import IndexSelection


class HistorySelection(IndexSelection):
    """Keep all turns by default; keep/skip configure a sparse dialogue view.

    A turn contains its observation and complete model/tool exchanges, including
    repairs. Fixed task instructions and the active turn are always preserved
    by ConversationMemory. Image retention is configured separately.
    """


def protect_image_turn(message: Mapping[str, Any]) -> bool:
    content = message.get("content")
    if not isinstance(content, list) or not content:
        return False
    first = content[0]
    if not isinstance(first, Mapping):
        return False
    text = str(first.get("text") or "")
    return text.startswith(_ICL_MESSAGE_PREFIX) or text.startswith(_WATCH_MESSAGE_PREFIX)
