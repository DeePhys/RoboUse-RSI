"""Offline contracts joining native results, trace metadata and CLI reports."""

import json
from pathlib import Path

import pytest

from openrsi.analysis.roboprobe import discovery, efficiency, progress_svg
from openrsi.analysis.roboprobe.selection import SelectionConfig, select_attempts
from openrsi.analysis.roboprobe.trace_viewer import write_html
from openrsi.cli.roboprobe_analysis import report


def _native_case(batch, layout, *, success=True, planner="gpt55", run_id="native-run"):
    case = batch / "general_pickup" / f"seed-0-layout-{layout}"
    result = (
        case
        / "eval_result/RoboDojo/general_pickup/roboprobe_eef/arx_x5/0_action_type=joint"
        / run_id
    )
    result.mkdir(parents=True)
    (result / "_result.json").write_text(
        json.dumps(
            {
                "details": {"0": {"layout_id": layout, "success": success, "score": 0.75}},
            }
        )
    )
    trace = case / "roboprobe" / run_id / f"layout-{layout}"
    trace.mkdir(parents=True)
    (trace / "l3_inspect_transcript.json").write_text(
        json.dumps(
            {
                "schema_version": "l3-inspect-trace/v1",
                "task": "general_pickup",
                "layout_id": layout,
                "policy_config": {"planner": planner},
                "transcript": [
                    {
                        "accepted": True,
                        "tool": "give_up",
                        "usage": {"input_tokens": 10, "output_tokens": 4},
                    }
                ],
                "turns": [{"policy_step": 0, "decision": {"tool": "give_up"}}],
                "termination_reason": "give_up",
            }
        )
    )
    return result, trace


def test_native_batch_scores_and_efficiency_use_saved_planner_and_result(tmp_path):
    result, trace = _native_case(tmp_path / "batch", 51)
    inventory = tmp_path / "inventory.py"
    inventory.write_text("DIMENSION_TASKS = {'open': ['general_pickup']}\n")
    output = tmp_path / "scores.json"
    common = [
        "--eval-root",
        str(tmp_path / "batch"),
        "--planner",
        "gpt55",
        "--inventory",
        str(inventory),
        "--allow-partial",
    ]
    assert report(["scores", *common, "--output", str(output)]) == 0
    saved = json.loads(output.read_text())
    assert saved["micro"]["gpt55"]["score"] == 75.0
    assert saved["micro"]["gpt55"]["successes"] == 1
    assert saved["coverage"]["gpt55"] == {
        "selected": 1,
        "expected": 50,
        "missing": 49,
        "complete": False,
    }
    assert report(["efficiency", *common, "--output", str(output)]) == 0
    saved = json.loads(output.read_text())
    metrics = saved["planners"]["gpt55"]["overall"]
    assert metrics["tokens"]["total_tokens"] == 14
    assert metrics["give_up_and_success"] == 1  # simulator result overrides model stop intent
    assert metrics["with_transcript"] == 1
    attempts, warnings = discovery.discover_attempts(tmp_path / "batch", [])
    assert warnings == []
    assert attempts[0].policy_name == "RoboDojo_Agent_L3_Inspect_EEF@gpt55"
    assert attempts[0].video_dir == result
    assert attempts[0].trace_root == trace.parent


def test_native_policy_without_planner_metadata_is_not_assumed_astra(tmp_path):
    result, trace = _native_case(tmp_path, 0)
    (trace / "l3_inspect_transcript.json").unlink()
    attempts, _ = discovery.discover_attempts(tmp_path, [])
    assert attempts[0].policy_name.endswith("@unknown")
    assert discovery.result_policy_name("RoboDojo_Agent_L3_Inspect_EEF", "old-run").endswith(
        "@astra"
    )


def test_incomplete_table_requires_explicit_partial_request(tmp_path):
    _native_case(tmp_path, 0, planner="astra")
    with pytest.raises(SystemExit) as error:
        report(["scores", "--eval-root", str(tmp_path)])
    assert error.value.code == 2


def test_official_selection_deduplicates_and_admits_buffer_layouts(tmp_path):
    attempts = []
    for layout in [*range(49), 51]:
        attempts.append(
            discovery.Attempt(
                task="general_pickup",
                layout_id=layout,
                policy_name="RoboDojo_Agent_L3_Inspect_EEF@astra",
                run_id=f"old-{layout}",
                episode_index=0,
                success=False,
                score=0.0,
                video_dir=tmp_path,
                trace_root=None,
                finished_at=1.0,
            )
        )
    newer = discovery.Attempt(
        task="general_pickup",
        layout_id=51,
        policy_name="RoboDojo_Agent_L3_Inspect_EEF@astra",
        run_id="new",
        episode_index=0,
        success=True,
        score=1.0,
        video_dir=tmp_path,
        trace_root=None,
        finished_at=2.0,
    )
    selected, retries, slots, missing = select_attempts(
        [*attempts, newer],
        SelectionConfig(official_protocol=True),
        dimensions={"general_pickup": "open"},
    )
    assert (len(selected), retries, slots, missing) == (50, 0, 50, 0)
    assert next(attempt for attempt in selected if attempt.layout_id == 51).run_id == "new"


def test_missing_transcripts_do_not_dilute_token_means():
    traced = {
        "success": True,
        **efficiency.classify_episode(
            {
                "transcript": [
                    {
                        "tool": "done",
                        "accepted": True,
                        "usage": {"prompt_tokens": 10, "completion_tokens": 2},
                    }
                ],
            }
        ),
    }
    missing = {"success": False, **efficiency.missing_episode()}
    metrics = efficiency.summarize([traced, missing])
    assert metrics["tokens_per_traced_episode"]["total_tokens"] == 12
    assert metrics["missing_transcript"] == 1
    assert metrics["done"] == 1
    assert metrics["success_rate"] == 0.5


def test_trace_html_is_standalone_and_escapes_recorded_script_text(tmp_path):
    result, trace = _native_case(tmp_path / "batch", 0)
    video = result / "episode_0000000_cam_head_success.mp4"
    video.write_bytes(b"placeholder")
    payload = json.loads((trace / "l3_inspect_transcript.json").read_text())
    payload["instruction"] = "</script><script>throw new Error('injected')</script>"
    (trace / "l3_inspect_transcript.json").write_text(json.dumps(payload))
    output = tmp_path / "html/report.html"
    write_html(
        trace,
        result,
        output,
        episode_index=0,
        probe=lambda _: {
            "fps": 25.0,
            "frame_count": 1,
            "duration": 0.04,
            "width": 1,
            "height": 1,
        },
    )
    page = output.read_text()
    assert 'id="trace-manifest"' in page
    assert "fetch('api/manifest')" not in page
    assert payload["instruction"] not in page
    assert "episode_0000000_cam_head_success.mp4" in page


def test_published_grid_renders_all_selected_slots(tmp_path):
    source = (
        Path(__file__).resolve().parents[1]
        / "openrsi/config/references/roboprobe/astra_task_layouts.json"
    )
    data = progress_svg.load(source)
    assert len(data["rows"]) == 42
    rendered = progress_svg.render(data)
    assert "472 slots succeeded and 1628 remain open" in rendered
    assert "buffer" in rendered.lower()
    output = tmp_path / "progress.svg"
    assert report(["progress", "--output", str(output)]) == 0
    assert output.read_text() == rendered


def test_native_batch_comparison_has_coverage_without_official_delta(tmp_path):
    _native_case(tmp_path / "batch", 51, planner="astra")
    output = tmp_path / "compare.json"
    assert report(["compare", "--eval-root", str(tmp_path / "batch"), "--output", str(output)]) == 0
    policies = json.loads(output.read_text())["policies"]
    info = policies["RoboDojo_Agent_L3_Inspect_EEF@astra"]
    assert info["in_progress_episodes"] == 1
    assert info["episodes"] == 0
    assert info["delta"] is None
    assert info["success_rate"] is None


def test_shards_prefer_finished_verdict_and_keep_resume_progress(tmp_path):
    from openrsi.analysis.roboprobe.shards import merge

    first, second = tmp_path / "run-a", tmp_path / "run-b"
    first.mkdir()
    second.mkdir()
    (first / "_result.json").write_text(
        json.dumps(
            {
                "details": {
                    "0": {"layout_id": 0, "success": True, "score": 1},
                }
            }
        )
    )
    (tmp_path / "_resume_run-b.json").write_text(
        json.dumps(
            {
                "details": {
                    "0": {"layout_id": 0, "success": False, "score": 0},
                    "1": {"layout_id": 1, "success": False, "score": 0.5},
                }
            }
        )
    )
    merged = merge(tmp_path, trace_root=tmp_path / "trace", layout_total=3, run_globs=["run-*"])
    assert merged["success_layout_ids"] == [0]
    assert merged["failure_layout_ids"] == [1]
    assert merged["missing_layout_ids"] == [2]
    assert merged["layouts"][0]["source"] == "result"
    assert merged["layouts"][1]["source"] == "resume"


def test_layout_fill_reads_resume_completed_ids_without_details(tmp_path):
    from openrsi.analysis.roboprobe.layout_fill import plan

    (tmp_path / "run-a").mkdir()
    (tmp_path / "_resume_run-a.json").write_text(json.dumps({"completed_layout_ids": [0, 2]}))
    summary = plan(
        result_root=tmp_path,
        layout_total=3,
        run_globs=["run-*"],
        live_shards=[],
        live_fills=set(),
        occupied=set(),
        gpu_ids=[0],
    )
    assert summary["evaluated"] == [0, 2]
    assert summary["assignments"] == [{"gpu": 0, "layout_id": 1}]
