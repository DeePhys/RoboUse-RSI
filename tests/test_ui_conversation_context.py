"""UI labels retain recorded turns and image provenance across truncated windows."""

import json
from copy import deepcopy

import pytest

from robouse_rsi.ui.views.conversation_context import interaction_context
from robouse_rsi.ui.views.conversations import conversations
from robouse_rsi.ui.views.presentation import EventPresentation


def image(name, digest=None, encoding="data_url"):
    return {
        "artifact_ref": f"artifacts/images/{name}.jpg",
        "sha256": digest or name,
        "encoding": encoding,
    }


def observation(step, ref, source=None, **extra):
    state = {"observation_step": step, "robot_state": {"left_ee_pose": [0, 0, 1]}, **extra}
    if source is not None:
        state["source"] = source
    return {
        "role": "user",
        "content": [
            {"type": "input_text", "text": json.dumps(state)},
            {"type": "input_image", "image_url": ref},
            {"type": "input_text", "text": f'<OBSERVATION_END step="{step}"/>'},
        ],
    }


def projected(messages, public_images, **metadata):
    return {
        "operation_id": "request-op",
        "episode_id": "episode_000",
        "interaction": {
            "input": {"prompt": "Robot policy input", "images": public_images},
            "adapter_input": {"input": messages},
            "sources": [
                {
                    "event": "call.started",
                    "operation_id": "request-op",
                    "episode_id": "episode_000",
                    "data": metadata,
                }
            ],
        },
    }


def test_real_turn_45_shape_survives_truncated_conversation_window(tmp_path):
    # Compact fixture from pair700 0-shot request 45: its visible 18 attachments
    # are LIVE steps 0..417; the window starts here, not at episode turn 1.
    steps = [0, 10, 50, 60, 110, 120, 170, 180, 230, 240, 290, 300, 343, 353, 398, 408, 411, 417]
    images = [image(str(step)) for step in steps]
    adapter = {"input": [observation(step, ref) for step, ref in zip(steps, images)]}
    public = {"prompt": "Earlier images are history, not current state.", "images": images}
    base = {
        "episode_id": "episode_000",
        "operation_id": "8a785bd376664c6a96c19f92abebd2fa",
        "category": "llm",
        "role": "planner",
        "timestamp": "2026-11-09T09:57:12.092414+00:00",
    }
    rows = [
        {
            **base,
            "event_id": "evt_000004547",
            "sequence": 4547,
            "event": "call.started",
            "data": {
                "operation": "generate",
                "adapter": "codex_actions",
                "options": {
                    "directory": "/tmp/robouse-rsi-recording-fxkulshj/episode_000/request-0045-2fdac1bd"
                },
                "input_ref": adapter,
            },
        },
        {
            **base,
            "event_id": "evt_000004548",
            "sequence": 4548,
            "event": "request.submitted",
            "data": {"body": public},
        },
    ]
    original = deepcopy(rows)
    result = conversations(rows, EventPresentation(tmp_path))
    view = result["items"][0]["interaction"]
    assert view["turn"] == 45 and view["step"] == 417
    assert [entry["step"] for entry in view["input_image_context"]] == steps
    assert all(entry["source"] == "LIVE" for entry in view["input_image_context"])
    assert [entry["current"] for entry in view["input_image_context"]] == [False] * 17 + [True]
    assert all(entry["episode_id"] == "episode_000" for entry in view["input_image_context"])
    assert rows == original
    assert view["input"] == public and view["adapter_input"] == adapter


@pytest.mark.parametrize("message_key", ["input", "messages"])
def test_one_shot_and_repeated_images_keep_occurrence_provenance(message_key):
    same = image("same-bytes")
    latest = image("latest")
    messages = [
        observation(0, same, "TRAIN", episode_id="expert_episode"),
        observation(10, same, "TRAIN", episode_id="expert_episode"),
        observation(0, same),
        observation(10, latest),
    ]
    public = [{**ref, "encoding": "file"} for ref in [same, same, same, latest]]
    item = projected(messages, public, turn=7)
    item["interaction"]["adapter_input"] = {message_key: messages}
    result = interaction_context(item)
    labels = result["input_image_context"]
    assert result["turn"] == 7 and result["step"] == 10
    assert [entry["source"] for entry in labels] == ["TRAIN", "TRAIN", "LIVE", "LIVE"]
    assert [entry["step"] for entry in labels] == [0, 10, 0, 10]
    assert [entry["reference"] for entry in labels] == public
    assert [entry["current"] for entry in labels] == [False, False, False, True]
    assert labels[0]["episode_id"] == "expert_episode"


def test_ambiguous_deduplicated_image_and_unrelated_attachment_stay_unknown():
    same = image("same")
    external = image("external")
    item = projected([observation(0, same, "TRAIN"), observation(0, same)], [same, external])
    result = interaction_context(item)
    assert result["turn"] is None
    assert [entry["source"] for entry in result["input_image_context"]] == ["unknown", "unknown"]
    assert not any(entry["current"] for entry in result["input_image_context"])


def test_hash_match_requires_unambiguous_source_and_retains_public_reference():
    train, live = image("train", "identical"), image("live", "identical")
    copy = image("attachment-copy", "identical", "file")
    item = projected([observation(0, train, "TRAIN"), observation(0, live)], [copy])
    assert interaction_context(item)["input_image_context"][0]["source"] == "unknown"
    item["interaction"]["adapter_input"]["input"] = [observation(0, live)]
    context = interaction_context(item)["input_image_context"][0]
    assert context == {
        "reference": copy,
        "source": "LIVE",
        "step": 0,
        "current": True,
        "episode_id": "episode_000",
    }


def test_current_applies_to_latest_observation_occurrence_after_zero_step_rejection():
    ref = image("same-state")
    item = projected([observation(20, ref), observation(20, ref)], [ref, ref])
    labels = interaction_context(item)["input_image_context"]
    assert [entry["current"] for entry in labels] == [False, True]


def test_plain_images_and_unstructured_text_do_not_fabricate_provenance():
    ref = image("external")
    item = projected([], [ref], options={"directory": "/tmp/request-0045-example"})
    item["interaction"]["input"]["prompt"] = 'Expert demonstration {"observation_step": 999}'
    context = interaction_context(item)
    assert context == {
        "turn": None,
        "step": None,
        "input_image_context": [
            {"reference": ref, "source": "unknown", "step": None, "current": False}
        ],
    }


def test_observation_context_does_not_leak_across_messages_or_end_markers():
    current, external = image("current"), image("external")
    message = observation(3, current)
    message["content"].append({"type": "input_image", "image_url": external})
    unrelated = {"role": "user", "content": [{"type": "input_image", "image_url": external}]}
    item = projected([message, unrelated], [current, external, external])
    labels = interaction_context(item)["input_image_context"]
    assert [entry["source"] for entry in labels] == ["LIVE", "unknown", "unknown"]


def test_explicit_turn_wins_and_unrelated_feedback_metadata_is_ignored():
    item = projected(
        [], [], turn=8, adapter="codex_actions", options={"directory": "/tmp/request-0045-id"}
    )
    item["interaction"]["sources"].append(
        {
            "event": "call.started",
            "operation_id": "other",
            "episode_id": "episode_000",
            "data": {"turn": 99},
        }
    )
    assert interaction_context(item)["turn"] == 8


@pytest.mark.parametrize("invalid", [None, [], {"bad": "metadata"}])
def test_malformed_metadata_is_unknown_instead_of_breaking_the_conversation(invalid):
    ref = image("external")
    ref["sha256"] = invalid
    message = observation(10, ref, source=invalid)
    message["content"].insert(0, {"type": [], "text": "not an observation"})
    item = projected([message], [ref], adapter="codex_actions", options=invalid)
    result = interaction_context(item)
    assert result["turn"] is None
    if invalid is not None:
        assert result["step"] is None
        assert result["input_image_context"][0]["source"] == "unknown"
        assert not result["input_image_context"][0]["current"]


def test_ambiguous_request_index_does_not_become_a_turn_number():
    item = projected([], [], request_index=44)
    assert interaction_context(item)["turn"] is None
