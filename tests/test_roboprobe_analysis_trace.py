# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
import json

import pytest

from openrsi.analysis.roboprobe.trace_viewer import (
    HTML as TRACE_VIEWER_HTML,
)
from openrsi.analysis.roboprobe.trace_viewer import _official_result
from openrsi.analysis.roboprobe.trace_viewer import (
    build_manifest as build_trace_viewer_manifest,
)


@pytest.mark.parametrize(
    "status",
    [
        {"in_progress": True},
        {"failure_kind": "infrastructure"},
        {"official_success": [None]},
    ],
)
def test_incomplete_transcript_cannot_claim_an_official_outcome(tmp_path, status):
    audit = {"official_success": [True], **status}
    assert _official_result(audit, tmp_path, 0) == (None, None)


def test_official_result_takes_precedence_over_unfinished_transcript(tmp_path):
    (tmp_path / "_result.json").write_text(
        json.dumps({"details": {"0": {"success": True, "score": 1.0}}})
    )
    audit = {"in_progress": True, "official_success": [None]}
    assert _official_result(audit, tmp_path, 0) == (True, 1.0)


@pytest.mark.parametrize("outcome", ["give_up", "budget_give_up", "env_end"])
def test_l3_trace_viewer_builds_joint_decision_manifest(tmp_path, outcome):
    budget_exhausted = outcome == "budget_give_up"
    trace_dir = tmp_path / "trace"
    video_dir = tmp_path / "video"
    trace_dir.mkdir()
    video_dir.mkdir()
    for camera in ("head", "left_wrist", "right_wrist"):
        (video_dir / f"episode_0000000_cam_{camera}_fail.mp4").write_bytes(b"mp4")
    (video_dir / "_result.json").write_text(
        json.dumps(
            {
                "score": 0.0,
                "details": {"0": {"layout_id": 7, "success": False, "score": 0.0}},
            }
        )
    )
    (trace_dir / "l3_inspect_transcript.json").write_text(
        json.dumps(
            {
                "schema_version": "l3-inspect-trace/v1",
                "task": "general_pickup",
                "layout_id": 7,
                "instruction": "pick up the scissors",
                "termination_reason": None if outcome == "env_end" else "give_up",
                "in_progress": False if outcome == "env_end" else None,
                "official_success": [False],
                "policy_config": {
                    "azure_endpoint": "https://internal.example/api",
                    "policy_config": {
                        "flip_vision_ud": True,
                        "flip_vision_lr": False,
                    },
                    "prompt": {
                        "system": "Control the robot.",
                        "goal": ("Goal: pick up the scissors\n\nTASK RECIPE:\nUse the left arm."),
                        "tools": [{"name": "move_joints"}],
                    },
                },
                "turns": [
                    {
                        "policy_step": 0,
                        "observation": {
                            "state": {"left_joint1": 0.0},
                            "cameras": {
                                camera: {"start": 0, "end": 1, "frame": 0}
                                for camera in ("head", "left_wrist", "right_wrist")
                            },
                        },
                        "llm_calls": [
                            {
                                "call_index": 1,
                                "repair_attempt": 0,
                                "accepted": True,
                                "tool": "move_joints",
                                "content": "<plan>reach in</plan>",
                                "arguments": {
                                    "targets": {"left_joint1": 0.2},
                                    "note": "approach",
                                },
                                "usage": {"total_tokens": 12},
                            }
                        ],
                        "decision": {
                            "tool": "give_up" if budget_exhausted else "move_joints",
                            "arguments": {"reason": "LLM call budget exhausted"}
                            if budget_exhausted else {},
                            "target": {"left_joint1": 0.2},
                        },
                        "execution": {
                            "env_step_start": 0,
                            "env_step_end": 1,
                            "planned_waypoints": 1,
                            "executed_waypoints": 1,
                            "cameras": {
                                camera: {"start": 1, "end": 1}
                                for camera in ("head", "left_wrist", "right_wrist")
                            },
                        },
                    }
                ],
            }
        )
    )

    manifest = build_trace_viewer_manifest(
        trace_dir,
        video_dir,
        probe=lambda path: {
            "fps": 25.0,
            "frame_count": 1,
            "duration": 0.04,
            "width": 640,
            "height": 480,
        },
        episode_index=0,
    )

    assert manifest["episode"]["instruction"] == "pick up the scissors"
    assert manifest["episode"]["official_success"] is False
    assert manifest["episode"]["termination_reason"] == outcome
    assert manifest["episode"]["raw_termination_reason"] == (
        None if outcome == "env_end" else "give_up"
    )
    assert manifest["turns"][0]["tool"] == ("give_up" if budget_exhausted else "move_joints")
    assert manifest["turns"][0]["content"] == "<plan>reach in</plan>"
    assert manifest["turns"][0]["observation_frames"]["head"]["frame"] == 0
    assert manifest["turns"][0]["next_measured_state"] is None
    assert manifest["prompt"]["system"] == "Control the robot."
    assert "TASK RECIPE:" in manifest["prompt"]["goal"]
    assert manifest["prompt"]["tools"] == [{"name": "move_joints"}]
    assert "azure_endpoint" not in manifest["prompt"]
    assert manifest["vision_display"] == {
        "flip_ud": True,
        "flip_lr": False,
        "mask_cameras": [],
    }
    assert any("up-down" in warning for warning in manifest["warnings"])
    assert 'id="prompt-recipe"' in TRACE_VIEWER_HTML
    assert "<summary>System prompt</summary>" in TRACE_VIEWER_HTML
    assert "<summary>Tool schemas</summary>" in TRACE_VIEWER_HTML
    # The tool name is read from the turn rather than written into the page, so
    # the EEF condition's `move_eef` is labelled correctly too.
    assert "move_joints" not in TRACE_VIEWER_HTML
    assert "tool.textContent=turn.tool" in TRACE_VIEWER_HTML


def test_l3_trace_viewer_warns_about_missing_cameras_and_links_next_state(tmp_path):
    trace_dir = tmp_path / "trace"
    video_dir = tmp_path / "video"
    trace_dir.mkdir()
    video_dir.mkdir()
    (video_dir / "episode_0000000_cam_head_fail.mp4").write_bytes(b"mp4")
    turns = []
    for step, state in enumerate((0.0, 0.2)):
        turns.append(
            {
                "policy_step": step,
                "observation": {
                    "state": {"left_joint1": state},
                    "cameras": {"head": {"start": step, "end": step + 1, "frame": step}},
                },
                "llm_calls": [
                    {
                        "call_index": step + 1,
                        "accepted": True,
                        "tool": "move_joints",
                        "arguments": {"targets": {"left_joint1": state}},
                    }
                ],
                "decision": {"tool": "move_joints"},
                "execution": {
                    "env_step_start": step,
                    "env_step_end": step + 1,
                    "cameras": {"head": {"start": step + 1, "end": step + 1}},
                },
            }
        )
    (trace_dir / "l3_inspect_transcript.json").write_text(
        json.dumps(
            {
                "schema_version": "l3-inspect-trace/v1",
                "official_success": [False],
                "turns": turns,
            }
        )
    )

    manifest = build_trace_viewer_manifest(
        trace_dir,
        video_dir,
        probe=lambda path: {
            "fps": 25.0,
            "frame_count": 2,
            "duration": 0.08,
            "width": 640,
            "height": 480,
        },
        episode_index=0,
    )

    assert manifest["turns"][0]["next_measured_state"] == {"left_joint1": 0.2}
    assert any("left_wrist" in warning for warning in manifest["warnings"])
    assert any("right_wrist" in warning for warning in manifest["warnings"])
