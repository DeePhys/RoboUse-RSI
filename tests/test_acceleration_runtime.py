"""Acceleration reports need real scores, complete pairs and unique queue work."""

import json
import sys
import threading
from collections import Counter
from unittest.mock import patch

import pytest

from robouse_rsi.evaluation.comparison import acceleration
from robouse_rsi.evaluation.comparison.acceleration_cases import METHODS


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))
    return path


@pytest.mark.parametrize("success", [True, False])
def test_native_official_result_uses_per_layout_success(tmp_path, success):
    save(
        tmp_path / "eval_result/_result.json",
        {
            "success_rate": float(success),
            "eval_time": 1,
            "score": 100 if success else 80,
            "details": {"0": {"layout_id": 3, "success": success, "score": 1 if success else 0.8}},
        },
    )
    result = acceleration._native_result(tmp_path)
    assert result["execution_status"] == "completed"
    assert result["task_success"] is success


def test_native_decision_budget_preserves_real_score_and_steps(tmp_path):
    save(
        tmp_path / "_result.json",
        {
            "eval_time": 1,
            "details": {
                "0": {
                    "layout_id": 0,
                    "success": False,
                    "execution_status": "budget_exhausted",
                    "termination_reason": "max_dialogue_turns",
                    "executed_steps": 180,
                    "dialogue_turns": 20,
                    "max_dialogue_turns": 20,
                }
            },
        },
    )
    result = acceleration._native_result(tmp_path, {"layout": 0})
    assert result["execution_status"] == "budget_exhausted"
    assert result["task_success"] is False
    assert result["steps"] == 180
    assert result["termination_reason"] == "max_dialogue_turns"
    assert result["dialogue_turns"] == 20


def test_native_explicit_error_never_becomes_valid_task_score(tmp_path):
    save(
        tmp_path / "_result.json",
        {
            "eval_time": 1,
            "details": {
                "0": {
                    "layout_id": 0,
                    "success": True,
                    "execution_status": "error",
                }
            },
        },
    )
    result = acceleration._native_result(tmp_path)
    assert result["execution_status"] == "error"
    assert result["task_success"] is None


def test_interrupted_native_score_is_not_a_completed_episode(tmp_path):
    save(
        tmp_path / "_result.json",
        {
            "eval_time": 1,
            "success_rate": 1,
            "score": 100,
            "policy_error": {"error_type": "timeout"},
            "details": {
                "0": {
                    "layout_id": 0,
                    "success": True,
                    "score": 1,
                    "interrupted": True,
                    "score_kind": "interrupted_current_state",
                }
            },
        },
    )
    result = acceleration._native_result(tmp_path)
    assert result["execution_status"] not in {"completed", "budget_exhausted"}


def test_interrupted_layout_annotation_alone_excludes_native_score(tmp_path):
    save(
        tmp_path / "_result.json",
        {
            "eval_time": 1,
            "success_rate": 1,
            "score": 100,
            "details": {
                "0": {
                    "layout_id": 0,
                    "success": True,
                    "score": 1,
                    "interrupted": True,
                    "score_kind": "interrupted_current_state",
                }
            },
        },
    )
    result = acceleration._native_result(tmp_path)
    assert result["execution_status"] not in {"completed", "budget_exhausted"}


def test_missing_or_malformed_scores_do_not_become_task_failures(tmp_path):
    save(tmp_path / "result.json", ["not", "a", "result"])
    save(tmp_path / "capture-result.json", {"status": "capture_only", "success": None})
    result = acceleration._native_result(tmp_path)
    assert result["task_success"] is None
    assert result["execution_status"] == "recording_missing"


def test_worker_failure_cannot_be_mistaken_for_successful_execution(tmp_path):
    save(
        tmp_path / "worker/result.json",
        {
            "status": "worker_error",
            "success": False,
            "error": {"type": "ImportError"},
        },
    )
    result = acceleration._native_result(tmp_path)
    assert result["execution_status"] not in {"completed", "budget_exhausted"}


def test_unified_recording_uses_actual_control_step_count(tmp_path):
    save(
        tmp_path / "run/result.json",
        {
            "schema_version": "1.0",
            "run_id": "test-unified",
            "task": {"success": False},
            "execution": {"status": "budget_exhausted"},
            "metrics": {"control_steps": 37},
        },
    )
    result = acceleration._native_result(tmp_path)
    assert result["task_success"] is False
    assert result["steps"] == 37
    assert result["execution_status"] == "budget_exhausted"


def test_unfinished_unified_recording_falls_back_to_official_final_score(tmp_path):
    save(
        tmp_path / "icl/result.json",
        {
            "schema_version": "1.0",
            "run_id": "test-unified",
            "task": {"success": None},
            "execution": {"status": "running"},
            "metrics": {"control_steps": 7},
        },
    )
    path = save(
        tmp_path / "eval_result/_result.json",
        {
            "eval_time": 1,
            "success_rate": 0.0,
            "score": 80.0,
            "details": {"0": {"layout_id": 3, "success": False, "score": 0.8}},
        },
    )
    result = acceleration._native_result(tmp_path)
    assert result["task_success"] is False
    assert result["execution_status"] == "completed"
    assert result["result_path"] == str(path)


def phase(output, mode, *, resumed=False, rows=None):
    directory = output / "phases" / f"00-roboicl-{mode}"
    rows = rows if rows is not None else [{"status": "completed", "task_success": True}]
    save(
        directory / "phase.json",
        {
            "method": "roboicl",
            "mode": mode,
            "workers": 1 if mode == "baseline" else 2,
            "status": "completed",
            "expected_cases": len(rows),
            "elapsed_seconds": 20 if mode == "baseline" else 10,
            "resumed": resumed,
        },
    )
    for index, row in enumerate(rows):
        save(
            directory / "queue/completed" / f"{index}.json",
            {
                "item_id": f"case-{index}",
                "records": [{"metadata": row}],
            },
        )


def test_report_counts_task_failure_but_excludes_execution_failure(tmp_path):
    rows = [
        {"status": "completed", "task_success": True},
        {"status": "completed", "task_success": False},
        {"status": "error", "task_success": False},
    ]
    phase(tmp_path, "baseline", rows=rows)
    phase(tmp_path, "accelerated", rows=rows)
    result = acceleration.report(tmp_path)
    assert all(p["success_rate"] == 0.5 and p["execution_errors"] == 1 for p in result["phases"])
    assert result["comparisons"][0]["comparable"] is False
    assert result["comparisons"][0]["speedup"] is None


@pytest.mark.parametrize("resumed_mode", ["baseline", "accelerated"])
def test_resumed_phase_never_reports_speedup(tmp_path, resumed_mode):
    for mode in ("baseline", "accelerated"):
        phase(tmp_path, mode, resumed=mode == resumed_mode)
    result = acceleration.report(tmp_path)
    assert result["comparisons"][0]["speedup"] is None
    assert result["comparisons"][0]["comparable"] is False


def test_complete_pair_reports_measured_speedup(tmp_path):
    for mode in ("baseline", "accelerated"):
        phase(tmp_path, mode)
    result = acceleration.report(tmp_path)
    assert result["comparisons"][0]["speedup"] == 2
    assert result["comparisons"][0]["scope"] == "scheduling_only"


def test_report_discloses_different_executed_work_and_failure_counts(tmp_path):
    phase(
        tmp_path,
        "baseline",
        rows=[
            {
                "status": "completed",
                "task_success": False,
                "steps": 183,
                "metrics": {"llm_calls": 21},
            }
        ],
    )
    phase(
        tmp_path,
        "accelerated",
        rows=[
            {
                "status": "completed",
                "task_success": False,
                "steps": 200,
                "metrics": {"llm_calls": 17},
            }
        ],
    )
    result = acceleration.report(tmp_path)
    comparison = result["comparisons"][0]
    assert comparison["speedup"] == 2
    assert comparison["time_reduction_percent"] == 50
    assert comparison["comparison_notes"] == ["control_steps_differ", "llm_calls_differ"]
    assert comparison["baseline_workload"]["control_steps"] == 183
    assert result["summary"] == {
        "attempted_cases": 2,
        "completed_cases": 2,
        "execution_errors": 0,
        "task_successes": 0,
        "comparable_methods": 1,
    }


def test_resuming_between_completed_and_unstarted_arms_excludes_speedup(tmp_path, monkeypatch):
    config = {"output": str(tmp_path), "methods": ["roboicl"], "machine": {}}
    save(tmp_path / "config.json", config)
    phase(tmp_path, "baseline")

    def resumed_phase(config, method, mode, directory, stop, resume):
        phase(tmp_path, mode)
        return json.loads((directory / "phase.json").read_text())

    monkeypatch.setattr(acceleration, "_phase", resumed_phase)
    monkeypatch.setattr(
        "robouse_rsi.evaluation.comparison.preflight.check_runtime_dependencies", lambda *_: []
    )
    monkeypatch.setattr(
        acceleration.importlib.metadata, "version", lambda _: acceleration.KIT_VERSION
    )
    acceleration.run(config, resume=True)
    result = acceleration.report(tmp_path)
    assert result["comparisons"][0]["speedup"] is None
    assert result["comparisons"][0]["comparable"] is False


def test_two_kit_workers_execute_each_case_once_and_resume_keeps_counts(tmp_path, monkeypatch):
    pytest.importorskip("roboscope_kit")
    cases = [{"task": "stack_bowls", "seed": 0, "layout": i} for i in range(6)]
    config = {"workers": 2, "sam3_workers": 1, "cases": cases}
    observed = Counter()
    guard = threading.Lock()
    barrier = threading.Barrier(2)

    def run_case(config, method, mode, case, directory, worker, address, stop):
        with guard:
            observed[case["layout"]] += 1
        if case["layout"] < 2:
            barrier.wait(timeout=5)
        return {
            "status": "completed",
            "task_success": case["layout"] % 2 == 0,
            "steps": 10,
            "elapsed_seconds": 0.01,
            "case": case,
        }

    monkeypatch.setattr(acceleration, "_case", run_case)
    directory = tmp_path / "phases/00-roboicl-accelerated"
    state = acceleration._phase(
        config, "roboicl", "accelerated", directory, threading.Event(), False
    )
    assert state["status"] == "completed", state
    assert observed == Counter(dict.fromkeys(range(6), 1))
    result = acceleration.report(tmp_path)
    assert result["phases"][0]["completed_cases"] == 6
    assert result["phases"][0]["successes"] == 3
    resumed = acceleration._phase(
        config, "roboicl", "accelerated", directory, threading.Event(), True
    )
    assert resumed["resumed"] is True
    assert observed == Counter(dict.fromkeys(range(6), 1))
    assert acceleration.report(tmp_path)["phases"][0]["completed_cases"] == 6


def test_eight_method_machine_config_dry_run_checks_assets_without_starting_processes(tmp_path):
    data = tmp_path / "data"
    save(data / "Assets/Eval_Layout/RoboDojo/arx_x5/0/stack_bowls_0.json", {})
    path = save(
        tmp_path / "evaluation.json",
        {
            "version": 1,
            "output": str(tmp_path / "output"),
            "methods": list(METHODS),
            "cases": [{"task": "stack_bowls", "seed": 0, "layout": 0}],
            "policy": {"model": "pi05_rlinf", "settings": {}},
            "machine": {
                "controller_python": sys.executable,
                "sim_python": sys.executable,
                "policy_python": sys.executable,
                "data_root": str(data),
            },
        },
    )
    with (
        patch("robouse_rsi.integrations.models.preflight.preflight_model") as preflight,
        patch("subprocess.Popen") as process,
    ):
        result = acceleration.load_config(path)
    preflight.assert_called_once()
    process.assert_not_called()
    assert result["methods"] == list(METHODS)
    assert result["workers"] == 2
    assert result["sam3_workers"] == 1
