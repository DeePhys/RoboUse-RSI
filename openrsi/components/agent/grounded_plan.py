# Copyright 2026 The RPent Authors.
# Licensed under the Apache License, Version 2.0.
# Adapted from robots/robodojo/flash/{plan,replay}.py at
# RLinf/RPent 0e406bb96d670d0c18a4cea9a6ea047119661d19.
"""Frozen symbolic plans implemented as a tool-selecting Agent component.

Runtime still owns execution, cancellation, budget and all receipts. Grounding
uses fresh public depth and segmentation; no object truth or task score is read.
"""

import math
from copy import deepcopy
from uuid import uuid4

from openrsi.components.perception.mask_anchor import ANCHOR_METHOD, centroid_pixel
from openrsi.core.decisions import Decision, ToolCall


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


class GroundedPlanAgent:
    def __init__(self, plan, *, task, pick_attempts=3):
        if plan.get("task") != task:
            raise ValueError("Plan task identity mismatch")
        if type(pick_attempts) is not int or pick_attempts < 1:
            raise ValueError("pick_attempts must be positive")
        self.plan, self.pick_attempts = deepcopy(plan), pick_attempts
        self._program, self._pending = None, None
        self._finished = None

    def decide(self, request, **options):
        self.observation = request.observation
        if self._finished is not None:
            return self._finished
        if self._program is None:
            validate_plan(self.plan, request.capabilities)
            self._program = self._replay()
        try:
            if self._pending is None:
                operation, arguments = next(self._program)
            else:
                matching = [f for f in request.feedback if f.call.id == self._pending]
                if len(matching) != 1:
                    raise ValueError("Replay requires the previous call's real feedback")
                feedback = matching[0]
                if feedback.outcome.status != "completed":
                    raise RuntimeError(f"Replay tool stopped: {feedback.call.name}")
                data = feedback.outcome.data.get("feedback", feedback.outcome.data)
                if data.get("error") or data.get("terminated") or data.get("truncated"):
                    raise RuntimeError("Replay observation reports an error or episode end")
                if feedback.call.name == "move_to" and data.get("reached") is not True:
                    raise RuntimeError("Waypoint not reached")
                operation, arguments = self._program.send(data)
            call = ToolCall(uuid4().hex, operation, arguments)
            self._pending = call.id
            return Decision("call", (call,))
        except StopIteration:
            self._finished = Decision(
                "finish",
                result={
                    "message": "Frozen plan exhausted; task success requires the environment verdict."
                },
            )
        except RuntimeError as exc:
            self._finished = Decision(
                "finish", result={"message": str(exc), "replay_completed": False}
            )
        return self._finished

    def _locate(self, anchor, camera="cam_head"):
        result = yield (
            "segment",
            {"text_prompt": anchor["query"], "camera": camera, "min_score": anchor["min_score"]},
        )
        if result.get("found") is not True:
            raise RuntimeError("Anchor not visible")
        row, col = centroid_pixel(result)
        result = yield "back_project", {"row": row, "col": col, "camera": camera}
        return vector(result["world_xyz"])

    def _move(self, entry):
        anchor = self.plan["anchors"][entry["anchor"]]
        point = yield from self._locate(anchor)
        if camera := anchor["refine_camera"]:
            refined = yield from self._locate(anchor, camera)
            if math.dist(refined, point) > 0.05:
                raise RuntimeError("Wrist/head anchor disagreement")
            point = refined
        yield (
            "move_to",
            {**entry["arguments"], "xyz": [a + b for a, b in zip(point, entry["offset"])]},
        )

    def _held(self, anchor, result):
        if result.get("grasp_detected", result.get("success")) is not True:
            return False
        for arm in ("left", "right"):
            state = self.observation.robot_state
            pose, grip = state.get(f"{arm}_ee_pose"), state.get(f"{arm}_ee_joint_state")
            if pose is None or grip is None or float(grip[0]) >= 0.55:
                continue
            try:
                point = yield from self._locate(anchor, f"cam_{arm}_wrist")
            except RuntimeError:
                continue
            if math.dist(point, vector(list(pose[:3]))) <= 0.12:
                return True
        return False

    def _replay(self):
        for anchor in self.plan["anchors"].values():
            yield from self._locate(anchor)
        previous = None
        for entry in self.plan["actions"]:
            if entry["action"] == "move_to":
                yield from self._move(entry)
                previous = entry
            elif entry["action"] == "pi0_pick":
                anchor = self.plan["anchors"][entry["anchor"]]
                for attempt in range(self.pick_attempts):
                    result = yield "pi0_pick", entry["arguments"]
                    if (yield from self._held(anchor, result)):
                        break
                    if (
                        attempt == self.pick_attempts - 1
                        or previous is None
                        or previous["anchor"] != entry["anchor"]
                    ):
                        raise RuntimeError("Grasp not held; replay stopped")
                    yield from self._move(previous)
                previous = None
            else:
                yield entry["action"], entry["arguments"]
                previous = None
