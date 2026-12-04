# Adapted from RoboICL (MIT). See licenses/RoboICL-MIT.txt.


def observation_end(step):
    """A stable TRAIN/LIVE view delimiter, not an episode-completion signal."""
    if type(step) is not int or step < 0:
        raise ValueError("observation delimiter requires a nonnegative step")
    return {"type": "input_text", "text": f'<OBSERVATION_END step="{step}"/>'}


def anchored_breakpoints(inputs, fixed_length, stable_live_length):
    """Mark text cache boundaries for completed observations and gaps inside the stable LIVE
    prefix. The rolling tail stays unmarked until its anchor closes.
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
    """Keep earlier cache boundaries and mark the text before the first retained image. That
    text survives image pruning and can serve subsequent reads.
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
