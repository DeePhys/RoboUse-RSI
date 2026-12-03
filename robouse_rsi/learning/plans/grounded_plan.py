# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0.
# Adapted from robots/robodojo/flash/generate.py at
# 0e406bb96d670d0c18a4cea9a6ea047119661d19.
from robouse_rsi.context.knowledge.grounded_plan import validate_plan, vector
from robouse_rsi.context.protocols.layered_files import safe_name
from robouse_rsi.robotics.perception.mask_anchor import ANCHOR_METHOD, centroid_pixel

ACTIONS = {"move_to", "set_gripper", "pi0_pick"}


def generate_plan(
    trace: list[dict], task: str, *, refine_camera: str | None = None, capabilities
) -> dict:
    """Associate head-camera mask-centroid depth with command offsets.

    Require a new segment/depth pair after motion; ambiguous or unsupported
    motion traces fail closed rather than inventing an anchor.
    """
    anchors = {}
    actions = []
    segment = None
    measured = None
    for entry in trace:
        name = entry["action"]
        arguments = entry["arguments"]
        result = entry["result"]
        if result.get("error"):
            raise ValueError("Cannot freeze a failed tool call")
        if name == "segment":
            segment = (
                (arguments, result)
                if result.get("found") and arguments.get("camera", "cam_head") == "cam_head"
                else None
            )
            measured = None
        elif name == "back_project":
            if segment is None or arguments.get("camera", "cam_head") != "cam_head":
                raise ValueError("Depth must follow head-camera segmentation")
            query = segment[0]["text_prompt"]
            row, col = centroid_pixel(segment[1])
            if (arguments["row"], arguments["col"]) != (row, col):
                raise ValueError("Depth pixel must be the segmentation mask centroid")
            measured = (query, vector(result["world_xyz"]))
            anchor = {
                "query": query,
                "method": ANCHOR_METHOD,
                "refine_camera": refine_camera,
                "min_score": segment[0].get("min_score", 0.2),
            }
            if query in anchors and anchors[query] != anchor:
                raise ValueError("A symbolic anchor must retain its segmentation threshold")
            anchors[query] = anchor
        elif name in ACTIONS:
            if measured is None:
                raise ValueError("Each action requires a fresh measured symbolic anchor")
            query, anchor_position = measured
            action_arguments = dict(arguments)
            offset = None
            if name == "move_to":
                target = vector(action_arguments.pop("xyz"))
                offset = [
                    round(target_coord - anchor_coord, 8)
                    for target_coord, anchor_coord in zip(target, anchor_position)
                ]
            actions.append(
                {"action": name, "arguments": action_arguments, "anchor": query, "offset": offset}
            )
            segment = measured = None
        else:
            raise ValueError(f"Unsupported recorded action: {name}")
    return validate_plan(
        {"version": 2, "task": safe_name(task), "anchors": anchors, "actions": actions},
        capabilities,
    )
