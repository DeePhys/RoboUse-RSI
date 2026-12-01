# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Persistent text-only cache boundaries through completed fixed anchors."""


def observation_end(step):
    """A stable TRAIN/LIVE view delimiter, not an episode-completion signal."""
    if type(step) is not int or step < 0:
        raise ValueError("observation delimiter requires a nonnegative step")
    return {"type": "input_text", "text": f'<OBSERVATION_END step="{step}"/>'}


def anchored_breakpoints(inputs, fixed_length, stable_live_length):
    """Locate cache boundaries only within the immutable LIVE prefix; never mutate input.

    ``stable_live_length`` comes from trajectory rendering and ends after the
    latest fixed anchor chunk (or the initial observation). Complete retained
    observations and closed gaps within that prefix get text-only boundaries.
    A growing gap, rolling latest chunk, current nonfixed RGB and correction
    tail remain unmarked until a fixed anchor closes the history before them.
    """
    if (
        type(fixed_length) is not int
        or fixed_length < 0
        or type(stable_live_length) is not int
        or stable_live_length < 0
        or fixed_length + stable_live_length > len(inputs)
    ):
        raise ValueError("cache frontier must be within the rendered request")
    positions = []
    for index in range(fixed_length, fixed_length + stable_live_length):
        item = inputs[index]
        content = item.get("content")
        if item.get("role") != "user" or not isinstance(content, list) or not content:
            continue
        if content[-1].get("type") != "input_text":
            raise ValueError(
                "Anchored observation cache boundary must follow all RGB on a text footer"
            )
        positions.append({"input_index": index, "content_index": len(content) - 1})
    return positions


def history_breakpoints(inputs, archive, visual, trim_count, every, fixed_length):
    """Locate established read boundaries in a pruned request without mutation.

    Cache the last supported text block before the first retained image. That
    text survives when the image is replaced on the next pruning event. Keep
    all previous frontiers: removing older markers caused DMX to fall back to
    the fixed prefix in the integration probe. Lookup boundaries are not the
    same as the provider's four cache-write slots. Never rotate old markers.
    Derivation from archive positions is deterministic across retries/builds.
    """
    if type(every) is not int or every < 1:
        raise ValueError("Cache interval must be a positive integer")
    positions = []
    for count in range(every, trim_count + 1, every):
        if count <= 0 or count >= len(visual):
            continue
        frontier = visual[count]
        image_index = next(
            j
            for j, part in enumerate(archive[frontier]["content"])
            if part.get("type") == "input_image"
        )
        position = None
        for i in range(frontier, fixed_length - 1, -1):
            item = inputs[i]
            content = item.get("content")
            if item.get("role") not in ("user", "developer") or not isinstance(content, list):
                continue
            limit = image_index if i == frontier else len(content)
            for j in range(limit - 1, -1, -1):
                if content[j].get("type") == "input_text":
                    position = (i, j)
                    break
            if position is not None:
                break
        if position is not None and position not in positions:
            positions.append(position)
    return [{"input_index": i, "content_index": j} for i, j in positions]
