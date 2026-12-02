"""Analysis boundaries, migrated online evidence, and saved-artifact rendering."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def test_telemetry_separates_missing_measurements_from_measured_discrepancy():
    from robouse_rsi.context.assembly.telemetry import telemetry_lines
    from robouse_rsi.evaluation.detection.telemetry import telemetry_findings

    assert telemetry_findings([{}]) == []
    assert telemetry_findings([{"moved_cm": [None, 0]}]) == []
    assert telemetry_findings([{"track_err_rad": 0.15, "moved_cm": [1, 1]}]) == []
    low = telemetry_findings([{"moved_cm": [0.1, 0.2]}])[0]
    assert low.label == "low_motion"
    large = telemetry_findings([{"track_err_arm_rad": [0.3, 0], "moved_cm": [0, 0]}])[0]
    assert large.label == "joint_error" and large.details["errors_rad"] == {"left": 0.3}
    tel = {
        "chunks": [{"chunk": 1, "t": [0, 5], "track_err_arm_rad": [0.3, 0], "moved_cm": [0, 0]}],
        "active_arm": "left",
        "eef_now": {"left": [1, 2, 3, 1, 0, 0, 0], "right": [4, 5, 6, 1, 0, 0, 0]},
    }
    text = "\n".join(
        telemetry_lines(
            tel,
            {"committed_timestep": 5, "max_steps": 20},
            findings=telemetry_findings(tel["chunks"]),
        )
    )
    assert large.reason in text
    # Existing driver extracts the last matching position as the active arm.
    poses = [line for line in text.splitlines() if "End-effector is now at" in line]
    assert poses[-1].startswith("left hand")
    assert "Policy steps used so far: 5 of 20" in text


def test_montage_preserves_camera_rows_endpoints_and_legacy_filename(tmp_path):
    from PIL import Image

    from robouse_rsi.utils.image.montage import write_montage

    frames = [{"primary": [[[i, 0, 0]]], "wrist": [[[0, i, 0]]]} for i in range(12)]
    result = write_montage(
        frames, list(range(12)), tmp_path, max_cols=3, filename="wam_montage.png"
    )
    assert result["shown_steps"] == [0, 6, 11]
    with Image.open(result["montage"]) as image:
        assert image.size == (3, 2)
        assert image.getpixel((2, 0)) == (11, 0, 0)
        assert image.getpixel((2, 1)) == (0, 11, 0)
    assert write_montage([], [], tmp_path)["montage"] is None


def test_live_status_tolerates_empty_and_incomplete_logs_but_summary_rejects_corruption(
    tmp_path, capsys
):
    from robouse_rsi.evaluation.metrics import summarize
    from robouse_rsi.evaluation.records import status

    dump(tmp_path / "run.json", {})
    log = tmp_path / "astra/session/decisions.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("")
    status.run(tmp_path)
    log.write_text('{"step": 2}\n{"step":')
    status.run(tmp_path)
    assert "last decision step: 2" in capsys.readouterr().out
    with pytest.raises(json.JSONDecodeError):
        summarize.run(tmp_path)


def test_summary_uses_recorded_metadata_and_does_not_assign_unknown_provider(tmp_path):
    from robouse_rsi.evaluation.metrics.summarize import run

    first, second = tmp_path / "a", tmp_path / "b"
    dump(first / "run.json", {"robodojo_task": "pick_scissors", "provider": "responses"})
    dump(second / "run.json", {})
    dump(first / "result.json", {"score": 0})
    (first / "observations.jsonl").write_text('{"step": 3}\n')
    (first / "codex_transport.jsonl").write_text(
        '{"event":"completed", "usage":{"input_tokens":12}, "elapsed_s":2}\n'
    )
    run(tmp_path)
    values = json.loads((tmp_path / "summary.json").read_text())
    assert values[0]["task"] == "pick_scissors" and values[0]["backend"] == "responses"
    assert values[0]["executed_steps"] == 3 and values[0]["tokens"]["input_tokens"] == 12
    assert values[1]["backend"] is None and values[1]["task"] is None
    assert "official_reproduction" not in values[0]


def test_posthoc_uses_structured_agent_and_preserves_online_score(tmp_path):
    from robouse_rsi.evaluation.runners.audit import audit
    from robouse_rsi.orchestration.agents import StructuredAgent

    evidence = tmp_path / "trajectory/supervision"
    dump(evidence / "observations/000.json", {"image": "frame.png", "task": "pick scissors"})
    dump(evidence / "result.json", {"success": False, "score": 0})
    before = (evidence / "result.json").read_bytes()
    verdict = {
        "assessment": "uncertain",
        "evidence": ["object obscured"],
        "missed_risks": "unknown",
        "suggested_changes": "review another view",
    }
    service = Mock()
    service.call.return_value = verdict
    result = audit(tmp_path, reviewer=StructuredAgent(service))
    assert result == verdict
    assert json.loads((tmp_path / "posthoc-judge/output.json").read_text()) == verdict
    assert (evidence / "result.json").read_bytes() == before
    payload = service.call.call_args.args[0]
    assert payload["images"] == ["frame.png"]
    assert '"score"' not in payload["prompt"]
    assert service.call.call_args.kwargs["operation"] == "generate"


def test_analysis_cli_only_requests_review_explicitly(tmp_path, monkeypatch):
    import robouse_rsi.evaluation.records.supervision as display
    import robouse_rsi.evaluation.runners.audit as reviews
    from robouse_rsi.cli.commands.analysis import report as main

    render, audit = Mock(return_value=0), Mock()
    monkeypatch.setattr(display, "run", render)
    monkeypatch.setattr(reviews, "audit", audit)
    assert main(["supervision", str(tmp_path)]) == 0
    audit.assert_not_called()
    main(["supervision", str(tmp_path), "--audit", "--reviewer-config", "review.json"])
    assert audit.call_args.kwargs["reviewer_config"] == Path("review.json")
    with pytest.raises(SystemExit):
        main(["status", str(tmp_path), "--audit"])


@pytest.fixture
def recorded_videos(tmp_path):
    ffmpeg = pytest.importorskip("imageio_ffmpeg")
    pytest.importorskip("matplotlib")
    import numpy as np

    paths = []
    for camera in ("cam_left_wrist", "cam_head", "cam_right_wrist"):
        path = tmp_path / f"{camera}_test.mp4"
        writer = ffmpeg.write_frames(str(path), (16, 16), fps=2)
        writer.send(None)
        for value in (20, 60, 100, 140):
            writer.send(np.full((16, 16, 3), value, dtype=np.uint8))
        writer.close()
        paths.append(str(path))
    return paths


def test_visualize_exports_each_episode_with_its_actual_task(tmp_path, recorded_videos):
    from robouse_rsi.evaluation.visualization import run

    summaries = []
    for i, task in enumerate(("pick_scissors", "general_pickup"), 1):
        directory = tmp_path / f"episode-{i}"
        dump(directory / "run.json", {"task": task, "model": "test-model"})
        state = {side + "_ee_pose": [0, 0, 0, 1, 0, 0, 0] for side in ("left", "right")}
        (directory / "observations.jsonl").write_text(
            json.dumps({"step": 10, "state": state}) + "\n"
        )
        summaries.append(
            {
                "run": str(directory),
                "executed_steps": 10,
                "decisions": 1,
                "videos": recorded_videos,
                "result": {"score": 0},
            }
        )
    dump(tmp_path / "summary.json", summaries)
    run(tmp_path)
    for i, task in enumerate(("pick_scissors", "general_pickup"), 1):
        output = tmp_path / "visualization"
        assert (output / f"episode-{i}-three-cameras-slow.mp4").stat().st_size > 0
        report = (output / f"episode-{i}-README.txt").read_text()
        assert task in report and "test-model" in report and "align_blocks" not in report
        assert "[0, 1, 2, 3]" in report  # Frame indices, not the ten executed actions.


@pytest.mark.parametrize("threshold", [None, 4])
def test_supervision_report_only_uses_recorded_threshold(tmp_path, recorded_videos, threshold):
    from robouse_rsi.evaluation.records.supervision import run

    trajectory = tmp_path / "trajectory"
    trajectory.mkdir()
    for video in recorded_videos:
        (trajectory / Path(video).name).symlink_to(video)
    evidence = trajectory / "supervision"
    result = {"steps": 10, "success": False}
    if threshold is not None:
        result["supervision"] = {"risk_threshold": threshold}
    dump(evidence / "result.json", result)
    (evidence / "events.jsonl").write_text('{"event":"screen","screened_window":1,"risk":6}\n')
    run(tmp_path)
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["risk_threshold"] == threshold
    assert summary["success"] is False
