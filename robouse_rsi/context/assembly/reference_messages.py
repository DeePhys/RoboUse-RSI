# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Serialize sampled TRAIN labels as tool history, without executing them."""

import json
from copy import deepcopy

from robouse_rsi.context.assembly.cache import observation_end
from robouse_rsi.context.assembly.observation_images import camera_input_parts


def tool_reference_messages(
    demo,
    header,
    *,
    cameras=("cam_head",),
    frame0_cameras=(),
    image_profile="thumbnail_jpeg",
    image_detail="low",
    image_layout="separate",
    include_end_marker=True,
):
    """Render prepared TRAIN records; source loading and validation belong to memory_in."""
    examples = demo["examples"]
    messages = []
    source_id = demo["source_id"]
    terminal = demo.get("terminal_observation")
    endpoints = demo["endpoints"]
    include_result_observations = demo["include_result_observations"]
    previous_result = 0
    for index, example in enumerate(examples):
        start, end = example["frame"], example["result_frame"]
        tensor = example["action_tensor"]
        observation = {
            "source": "TRAIN",
            "observation_step": start,
            "robot_state": example["state"],
        }
        if example["gap_before"] is not None:
            messages.append(deepcopy(example["gap_before"]))
        content = deepcopy(header) if index == 0 else []
        content.append({"type": "input_text", "text": json.dumps(observation, ensure_ascii=False)})
        selected_cameras = frame0_cameras if start == 0 and frame0_cameras else cameras
        if selected_cameras == ("cam_head",) and (image_profile, image_detail, image_layout) == (
            "thumbnail_jpeg",
            "low",
            "separate",
        ):
            content.append(
                {"type": "input_image", "detail": "low", "image_url": example["head_image"]}
            )
        else:
            content.extend(
                camera_input_parts(
                    start,
                    example["prompt_images"],
                    selected_cameras,
                    profile=image_profile,
                    detail=image_detail,
                    image_layout=image_layout,
                )
            )
        if include_result_observations:
            content.append(observation_end(start))
        messages.append({"role": "user", "content": content})
        call_id = f"train_{source_id}_{index}_{start}"
        messages.append(
            {
                "type": "function_call",
                "name": "act",
                "call_id": call_id,
                "arguments": json.dumps(
                    {"actions": tensor, "execution_note": ""},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            }
        )
        receipt = example["receipt"]
        messages.append(
            {
                "type": "function_call_output",
                "call_id": call_id,
                "output": json.dumps(receipt, ensure_ascii=False),
            }
        )
        if include_result_observations:
            endpoint = endpoints[end]
            observation = {
                "source": "TRAIN",
                "observation_step": end,
                "robot_state": endpoint["state"],
            }
            if terminal is not None and index == len(examples) - 1 and terminal["frame"] == end:
                observation["end_of_example"] = True
            content = [{"type": "input_text", "text": json.dumps(observation, ensure_ascii=False)}]
            content.extend(
                camera_input_parts(
                    end,
                    endpoint["prompt_images"],
                    cameras,
                    profile=image_profile,
                    detail=image_detail,
                    image_layout=image_layout,
                )
            )
            content.append(observation_end(end))
            messages.append({"role": "user", "content": content})
        previous_result = end
    if terminal is not None:
        if demo["terminal_gap"] is not None:
            messages.append(deepcopy(demo["terminal_gap"]))
        if not include_result_observations or terminal["frame"] != previous_result:
            content = [
                {
                    "type": "input_text",
                    "text": json.dumps(
                        {
                            "source": "TRAIN",
                            "observation_step": terminal["frame"],
                            "robot_state": terminal["state"],
                            "end_of_example": True,
                        },
                        ensure_ascii=False,
                    ),
                }
            ]
            content.extend(
                camera_input_parts(
                    terminal["frame"],
                    terminal["prompt_images"],
                    cameras,
                    profile=image_profile,
                    detail=image_detail,
                    image_layout=image_layout,
                )
            )
            if include_result_observations:
                content.append(observation_end(terminal["frame"]))
            messages.append({"role": "user", "content": content})
    if include_end_marker:
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": "END OF FIXED TASK REFERENCE. Subsequent observations belong to the active episode.",
                    }
                ],
            }
        )
    return messages
