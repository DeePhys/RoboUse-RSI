"""Rendering consumes prepared evidence; storage and provider encoding stay outside context."""

import json
from copy import deepcopy

import jsonschema
import numpy as np
import pytest

from robouse_rsi.config.context import ReviewPresentation
from robouse_rsi.config.image_profiles import image_encoding
from robouse_rsi.context.assembly.cache import (
    anchored_breakpoints,
    history_breakpoints,
    observation_end,
)
from robouse_rsi.context.assembly.reference_messages import tool_reference_messages
from robouse_rsi.integrations.benchmarks.references.robodojo.reference_prepare import (
    prepare_tool_reference,
)
from robouse_rsi.integrations.providers.responses_protocol import to_wire_payload
from robouse_rsi.orchestration.supervision.context import review_payload
from robouse_rsi.utils.image.processing import encode_camera_rgb, image_size


def reference():
    image = encode_camera_rgb(
        np.zeros((480, 640, 3), dtype=np.uint8), image_encoding("native_jpeg")
    )
    state = {"left_arm_joint_state": [0.0] * 6}
    examples = []
    for start in (0, 4):
        examples.append(
            {
                "frame": start,
                "result_frame": start + 2,
                "action_step_interval_inclusive": [start, start + 1],
                "action_tensor": [[0], [0]],
                "state": state,
                "result_state": state,
                "prompt_images": {"cam_head": image},
                "head_image": image,
                "result_prompt_images": {"cam_head": image},
            }
        )
    return {
        "sha256": "abc",
        "total_frames": 9,
        "examples": examples,
        "terminal_observation": {"frame": 8, "state": state, "prompt_images": {"cam_head": image}},
    }


def convert(rows, state):
    return [deepcopy(state) for _ in rows]


def test_reference_rendering_needs_no_source_after_preparation(monkeypatch):
    demo = reference()
    original = deepcopy(demo)
    prepared = prepare_tool_reference(
        demo, convert, image_profile="native_jpeg", include_result_observations=True
    )
    assert demo == original
    saved = deepcopy(prepared)
    import robouse_rsi.integrations.benchmarks.references.robodojo.reference_prepare as preparation

    def forbidden(*args, **kwargs):
        pytest.fail("Renderer tried to load source data")

    monkeypatch.setattr(preparation, "result_observations", forbidden)
    monkeypatch.setattr(preparation, "verify_training_manifest", forbidden)
    messages = tool_reference_messages(prepared, [], image_profile="native_jpeg")
    assert prepared == saved
    receipts = [
        json.loads(m["output"]) for m in messages if m.get("type") == "function_call_output"
    ]
    assert [r["executed_step_interval"] for r in receipts] == [[0, 2], [4, 6]]
    assert all(r["success"] is None and r["controller_events"] is None for r in receipts)
    assert receipts[0]["latest_tracking"]["left"]["max_joint_error_rad"] == 0
    assert prepared["examples"][1]["gap_before"] in messages
    assert prepared["terminal_gap"] in messages
    assert sum(p.get("type") == "input_image" for m in messages for p in m.get("content", [])) == 5


def test_invalid_reference_is_rejected_before_rendering():
    demo = reference()
    demo["examples"][1]["result_frame"] = 7
    with pytest.raises(ValueError, match="interval"):
        prepare_tool_reference(demo, convert)
    with pytest.raises(ValueError, match="truncate"):
        prepare_tool_reference(reference(), lambda rows, state: [])


def test_cache_selection_is_pure_and_wire_encoding_is_isolated():
    inputs = [
        {"role": "user", "content": [observation_end(0)]},
        {"type": "function_call", "name": "act"},
        {
            "role": "user",
            "content": [{"type": "input_image", "image_url": "data"}, observation_end(2)],
        },
    ]
    original = deepcopy(inputs)
    boundaries = anchored_breakpoints(inputs, 0, 3)
    assert boundaries == [
        {"input_index": 0, "content_index": 0},
        {"input_index": 2, "content_index": 1},
    ]
    assert inputs == original
    payload = {"input": inputs, "cache_boundaries": boundaries}
    wire = to_wire_payload(payload, "responses")
    assert "cache_boundaries" not in wire
    assert "prompt_cache_breakpoint" in wire["input"][2]["content"][1]
    assert inputs == original and payload["cache_boundaries"] == boundaries
    with pytest.raises(ValueError, match="text"):
        to_wire_payload(
            {"input": inputs, "cache_boundaries": [{"input_index": 2, "content_index": 0}]},
            "responses",
        )


def test_rolling_cache_keeps_text_frontier_without_mutating_input():
    inputs = [
        {
            "role": "user",
            "content": [
                {"type": "input_text", "text": str(i)},
                {"type": "input_image", "image_url": "data"},
            ],
        }
        for i in range(3)
    ]
    before = deepcopy(inputs)
    assert history_breakpoints(inputs, before, [0, 1, 2], 1, 1, 0) == [
        {"input_index": 1, "content_index": 0}
    ]
    assert inputs == before


def test_cache_positions_survive_reasoning_rejection_retry():
    from robouse_rsi.integrations.providers.responses_protocol import without_reasoning_replay

    payload = {
        "input": [
            {"role": "user", "content": [observation_end(0)]},
            {"type": "reasoning", "id": "r"},
            {"role": "user", "content": [observation_end(2)]},
        ],
        "cache_boundaries": [{"input_index": 2, "content_index": 0}],
    }
    retry, count = without_reasoning_replay(payload)
    assert count == 1 and len(payload["input"]) == 3
    wire = to_wire_payload(retry, "responses")
    assert wire["input"][1]["content"][0]["text"] == observation_end(2)["text"]
    assert "prompt_cache_breakpoint" in wire["input"][1]["content"][0]


def test_review_uses_runtime_threshold_and_executor_presentation():
    payload = review_payload(
        {"metadata": {}, "images": []},
        [],
        role="screen",
        risk_threshold=4,
        presentation=ReviewPresentation("an LLM using action primitives", "LLM executor"),
    )
    assert "4+" in payload["prompt"] and "7+" not in payload["prompt"]
    assert "LLM using action primitives" in payload["prompt"] and "frozen" not in payload["prompt"]
    verification = review_payload(
        {"metadata": {}, "images": []}, [], role="judge", risk_threshold=4, verification=True
    )
    jsonschema.validate(
        {"verdict": "continue", "plan": [], "reason": "progress"}, verification["schema"]
    )
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(
            {"verdict": "repair", "plan": [], "reason": "retry"}, verification["schema"]
        )
    with pytest.raises(ValueError, match="role"):
        review_payload({"metadata": {}, "images": []}, [], role="typo", risk_threshold=4)


def test_image_layout_preserves_native_dimensions_and_order():
    import base64
    from io import BytesIO

    from PIL import Image

    from robouse_rsi.config.image_profiles import TRIPTYCH_CAMERA_ORDER
    from robouse_rsi.context.assembly.observation_images import camera_input_parts

    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    images = {
        camera: encode_camera_rgb(
            np.full((480, 640, 3), color, dtype=np.uint8), image_encoding("native_jpeg")
        )
        for camera, color in zip(TRIPTYCH_CAMERA_ORDER, colors)
    }
    parts = camera_input_parts(
        0,
        images,
        tuple(reversed(TRIPTYCH_CAMERA_ORDER)),
        profile="native_jpeg",
        image_layout="triptych",
    )
    url = parts[0]["image_url"]
    assert image_size(url) == (1920, 480)
    with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as im:
        for i in range(3):
            assert im.getpixel((i * 640 + 320, 240))[i] > 250
    thumbnail = encode_camera_rgb(np.zeros((480, 640, 3), dtype=np.uint8), image_encoding())
    assert image_size(thumbnail) == (384, 288)
