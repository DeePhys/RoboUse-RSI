# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0.
# Adapted from robots/robodojo/flash/{plan,replay}.py at
# RLinf/RPent 0e406bb96d670d0c18a4cea9a6ea047119661d19.
"""Validate transferable grounded-plan knowledge without running an agent."""

import math

from robouse_rsi.robotics.perception.mask_anchor import ANCHOR_METHOD


def vector(value):
    if (
        not isinstance(value, list)
        or len(value) != 3
        or any(type(v) not in (int, float) or not math.isfinite(v) for v in value)
    ):
        raise ValueError("Expected a finite xyz vector")
    return [float(v) for v in value]


def validate_plan(plan, capabilities):
    import jsonschema

    if set(plan) != {"version", "task", "anchors", "actions"} or plan["version"] != 2:
        raise ValueError("Unsupported grounded plan version")
    anchors = plan["anchors"]
    if not isinstance(anchors, dict) or not anchors:
        raise ValueError("Grounded plan requires symbolic anchors")
    for anchor in anchors.values():
        if (
            set(anchor) != {"query", "method", "refine_camera", "min_score"}
            or anchor["method"] != ANCHOR_METHOD
        ):
            raise ValueError("Unsupported symbolic anchor")
        if not isinstance(anchor["query"], str) or not anchor["query"].strip():
            raise ValueError("Anchor needs a query")
        if type(anchor["min_score"]) not in (int, float) or not 0 <= anchor["min_score"] <= 1:
            raise ValueError("Invalid segmentation threshold")
        if anchor["refine_camera"] not in (None, "cam_left_wrist", "cam_right_wrist"):
            raise ValueError("Invalid refinement camera")
    if not isinstance(plan["actions"], list) or not 1 <= len(plan["actions"]) <= 200:
        raise ValueError("Plan must contain 1..200 actions")
    specs = {c.name: c.parameters for c in capabilities}
    if not {"segment", "back_project"} <= specs.keys():
        raise ValueError("Grounded replay requires segmentation and calibrated depth tools")
    for entry in plan["actions"]:
        if set(entry) != {"action", "arguments", "anchor", "offset"} or entry["action"] not in (
            "move_to",
            "set_gripper",
            "pi0_pick",
        ):
            raise ValueError("Unsupported grounded action")
        if entry["anchor"] not in anchors or entry["action"] not in specs:
            raise ValueError("Unknown anchor or unavailable action")
        args = dict(entry["arguments"])
        if entry["action"] == "move_to":
            if "xyz" in args:
                raise ValueError("Frozen moves must use anchor-relative offsets")
            offset = vector(entry["offset"])
            if math.dist(offset, [0, 0, 0]) > 0.5:
                raise ValueError("Waypoint offset exceeds limit")
            args["xyz"] = offset
        elif entry["offset"] is not None:
            raise ValueError("Only move_to has an offset")
        jsonschema.validate(args, specs[entry["action"]])
    return plan
