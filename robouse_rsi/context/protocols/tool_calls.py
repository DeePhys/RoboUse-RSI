# MIT License
#
# Copyright (c) 2026 RoboICL Authors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

# Adapted from RoboICL 17b379a6deea33f71bd31e05bd60d1daf627acfb.

"""Convert Responses-style tool calls and receipts to/from semantic memory events."""

import json
from copy import deepcopy

from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat
from robouse_rsi.context.memory.definition.unit import (
    Execution,
    MemoryEvent,
    MemoryUnit,
    ObservationRef,
    Provenance,
    TypedContent,
)


def omitted_interval(source, start, end, *, reason="unshown", summary=None, episode_id=None):
    """Return the same explicit gap marker for TRAIN and compressed LIVE.

    Intervals are half-open action intervals: action steps [start, end) connect
    observations at start and end. Episode boundaries may use null bounds.
    A supplied summary is a report of intent/metadata, never a success label.
    """
    if (start is None) != (end is None):
        raise ValueError("both gap bounds must be provided or both omitted")
    if start is not None and (
        type(start) is not int or type(end) is not int or not 0 <= start <= end
    ):
        raise ValueError("gap bounds must be nonnegative ordered integers")
    payload = {
        "source": str(source),
        "reason": str(reason),
        "omitted_action_interval": [start, end],
        "interval_convention": "[start,end)",
        "notice": (
            "Intermediate actions and observations are not shown. "
            "Do not infer continuity or task success across this gap."
        ),
    }
    if episode_id is not None:
        payload["episode_id"] = deepcopy(episode_id)
    if summary is not None:
        payload["summary"] = deepcopy(summary)
        payload["summary_scope"] = (
            "Reported action intent or execution metadata; "
            "not verified visual outcome or task success."
        )
    return {
        "role": "user",
        "content": [
            {
                "type": "input_text",
                "text": "<TRAJECTORY_GAP>"
                + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                + "</TRAJECTORY_GAP>",
            }
        ],
    }


class ToolCallProtocol:
    name = "tool_calls.v1"

    def decode(self, start, end, items, summary, *, episode_id, unit_id):
        if not isinstance(items, (list, tuple)):
            raise ValueError("items must be a list or tuple of response/receipt items")
        events = []
        for item in items:
            kind = item.get("type")
            if kind == "function_call":
                events.append(
                    MemoryEvent(
                        "proposal",
                        TypedContent(
                            "tool.call/v1",
                            {
                                "name": item["name"],
                                "arguments": json.loads(item["arguments"]),
                                "extensions": {
                                    k: deepcopy(v)
                                    for k, v in item.items()
                                    if k not in ("type", "call_id", "name", "arguments")
                                },
                            },
                        ),
                        item["call_id"],
                    )
                )
            elif kind == "function_call_output":
                events.append(
                    MemoryEvent(
                        "feedback",
                        TypedContent(
                            "tool.result/v1",
                            {
                                "result": json.loads(item["output"]),
                                "extensions": {
                                    k: deepcopy(v)
                                    for k, v in item.items()
                                    if k not in ("type", "call_id", "output")
                                },
                            },
                        ),
                        item["call_id"],
                    )
                )
            elif kind == "reasoning":
                events.append(
                    MemoryEvent(
                        "annotation",
                        TypedContent(
                            "responses.reasoning/v1",
                            {k: deepcopy(v) for k, v in item.items() if k != "type"},
                        ),
                    )
                )
            elif item.get("role") in ("user", "assistant", "system", "developer"):
                events.append(
                    MemoryEvent(
                        "annotation",
                        TypedContent(
                            "conversation.message/v1",
                            {
                                "speaker": item["role"],
                                "body": deepcopy(item["content"]),
                                "extensions": {
                                    k: deepcopy(v)
                                    for k, v in item.items()
                                    if k not in ("role", "content")
                                },
                            },
                        ),
                    )
                )
            else:
                raise UnsupportedMemoryFormat(f"Unsupported tool-call memory item: {kind!r}")
        data = summary or {}
        known = {
            "executed_steps",
            "predicted_steps",
            "discarded_prediction_steps",
            "controller_interrupted",
            "execution_note",
        }
        execution = Execution(
            data.get("executed_steps", end - start),
            data.get("predicted_steps"),
            data.get("discarded_prediction_steps"),
            data.get("controller_interrupted", False),
            data.get("execution_note", ""),
            tuple(data) if summary is not None else None,
            {k: deepcopy(v) for k, v in data.items() if k not in known},
        )
        return MemoryUnit(
            unit_id,
            episode_id,
            ObservationRef(episode_id, start),
            ObservationRef(episode_id, end),
            tuple(events),
            execution,
            Provenance(self.name),
        )

    def encode_unit(self, unit):
        result = []
        for event in unit.events:
            data = event.content.data
            schema = event.content.schema
            if schema == "tool.call/v1":
                result.append(
                    {
                        "type": "function_call",
                        "name": data["name"],
                        "call_id": event.correlation_id,
                        "arguments": json.dumps(data["arguments"]),
                        **deepcopy(data.get("extensions", {})),
                    }
                )
            elif schema == "tool.result/v1":
                result.append(
                    {
                        "type": "function_call_output",
                        "call_id": event.correlation_id,
                        "output": json.dumps(data["result"], ensure_ascii=False),
                        **deepcopy(data.get("extensions", {})),
                    }
                )
            elif schema == "responses.reasoning/v1":
                result.append({"type": "reasoning", **deepcopy(data)})
            elif schema == "conversation.message/v1":
                result.append(
                    {
                        "role": data["speaker"],
                        "content": deepcopy(data["body"]),
                        **deepcopy(data.get("extensions", {})),
                    }
                )
            else:
                raise UnsupportedMemoryFormat(f"{self.name} cannot encode {schema}")
        return result

    def observation(self, observation, reference):
        if observation.get("role") != "user" or not isinstance(observation.get("content"), list):
            raise UnsupportedMemoryFormat(
                "Expected a tool-call user observation with content parts"
            )
        parts = []
        images = {}
        state = {}
        for part in observation["content"]:
            kind = part.get("type")
            if kind == "input_text":
                parts.append(
                    {
                        "kind": "text",
                        "text": part["text"],
                        "extensions": {
                            k: deepcopy(v) for k, v in part.items() if k not in ("type", "text")
                        },
                    }
                )
                try:
                    decoded = json.loads(part["text"])
                except ValueError:
                    decoded = None
                if isinstance(decoded, dict) and "observation_step" in decoded:
                    if decoded["observation_step"] != reference.step:
                        raise ValueError("observation step does not match its reference")
                    state = decoded.get("robot_state", {})
            elif kind == "input_image":
                parts.append(
                    {
                        "kind": "image",
                        "uri": part["image_url"],
                        "attributes": {
                            k: deepcopy(v)
                            for k, v in part.items()
                            if k not in ("type", "image_url")
                        },
                    }
                )
                images[f"image_{len(images)}"] = part["image_url"]
            else:
                raise UnsupportedMemoryFormat(f"Unsupported observation part: {kind}")
        return TypedContent(
            "observation/v1",
            {
                "instruction": "",
                "step": reference.step,
                "robot_state": state,
                "episode_step_limit": None,
                "images": images,
                "presentation": {
                    "parts": parts,
                    "attributes": {
                        k: deepcopy(v)
                        for k, v in observation.items()
                        if k not in ("role", "content")
                    },
                },
            },
        )

    def encode_observation(self, observation):
        if observation.schema != "observation/v1" or "presentation" not in observation.data:
            raise UnsupportedMemoryFormat(
                "tool-call observation encoding requires ordered text/image presentation"
            )
        content = []
        presentation = observation.data["presentation"]
        for part in presentation["parts"]:
            if part["kind"] == "text":
                content.append(
                    {"type": "input_text", "text": part["text"], **deepcopy(part["extensions"])}
                )
            elif part["kind"] == "image":
                content.append(
                    {
                        "type": "input_image",
                        "image_url": part["uri"],
                        **deepcopy(part["attributes"]),
                    }
                )
            else:
                raise UnsupportedMemoryFormat(f"Unsupported observation part: {part['kind']}")
        return {"role": "user", "content": content, **deepcopy(presentation["attributes"])}

    def encode_gap(self, gap):
        return omitted_interval(
            gap.source,
            gap.start,
            gap.end,
            reason="compressed_history",
            summary={"chunks": list(gap.chunks)},
        )
