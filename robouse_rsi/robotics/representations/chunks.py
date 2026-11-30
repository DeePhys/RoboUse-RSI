"""Native command objects to the shared ActionChunk contract."""

from copy import deepcopy

from robouse_rsi.core.types import Action, ActionChunk


def native_chunk(rows, source="agent"):
    if (
        not isinstance(rows, (list, tuple))
        or not rows
        or any(not isinstance(x, dict) for x in rows)
    ):
        raise ValueError("Native action adapter requires a nonempty list of command objects")
    return ActionChunk(
        tuple(Action("robot", "native", deepcopy(row)) for row in rows), source=source
    )
