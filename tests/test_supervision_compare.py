"""Evidence integrity and portable rendering for the Spotter experiment viewer."""

import json
import re

import pytest

from openrsi.analysis.supervision_compare import build_dashboard_data, write_dashboard


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def manifest(tmp_path, conditions, **metadata):
    path = tmp_path / "manifest.json"
    dump(path, {"conditions": conditions, **metadata})
    return path


def test_paused_and_failed_conditions_never_invent_results(tmp_path):
    path = manifest(tmp_path, [
        {"name": "qwen", "status": "waiting_for_service", "reason": "Qwen unavailable"},
        {"name": "gpt", "status": "failed", "reason": "Startup failed"},
    ])
    conditions = build_dashboard_data(path)["conditions"]
    assert [item["success"] for item in conditions] == [None, None]
    assert all(not item["frames"] and not item["calls"] for item in conditions)
    assert conditions[0]["status"] == "waiting_for_service"
    assert conditions[1]["reason"] == "Startup failed"


def test_shell_evidence_aligns_frames_calls_repairs_and_final_treatment(tmp_path):
    directory = tmp_path / "original run"
    cell = directory / "lane0/jd-PnPCabToCounter_s500_ep0"
    window = cell / "w1"
    window.mkdir(parents=True)
    for step in (12, 25):
        for camera in ("primary", "secondary", "wrist"):
            (window / f"w_c00_t{step:04d}_{camera}.png").write_bytes(b"recorded image")
    (window / "wam_montage.png").write_bytes(b"recorded montage")
    (window / "telemetry.txt").write_text("Policy steps used so far: 25 of 900 (875 left)")
    dump(cell / "screen_w1.json", {"risk": 8, "flag": True, "why": "Stuck", "dt": 1.2})
    (cell / "p_w1.txt").write_text("Inspect the recorded window")
    dump(cell / "judge_w1.json", {"result": '{"verdict":"intervene"}', "usage": {"input_tokens": 8}})
    dump(cell / "verdict_w1.json", {"verdict": "intervene", "diagnosis": "Stuck"})
    dump(cell / "exec_w1_a1_r0.json", {"stop_reason": "checkpoint", "state": {"step_count": 30}})
    dump(cell / "plan_w1_a1_r0.json", [{"op": "lift", "dz": .05}])
    checkpoint = cell / "act1/a1r0/checkpoint.png"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_bytes(b"recorded checkpoint")
    # A control-arm frame must never be rendered as part of this treatment.
    ctrl = cell / "ctrl/c_c00_t0800_primary.png"
    ctrl.parent.mkdir()
    ctrl.write_bytes(b"control image")
    row = {"cell": cell.name, "task": "PnPCabToCounter", "seed": 500, "episode": 0,
           "treatment_success": True, "control_success": None, "judge_calls": 1,
           "interventions": 1, "window_chunks": 1, "events": [{"window": 1, "committed": 25}]}
    (directory / "results.jsonl").write_text(json.dumps(row) + "\n")
    path = manifest(tmp_path, [{"name": "gpt", "directory": "original run", "status": "completed",
                               "task": "PnPCabToCounter", "seed": 500, "episode": 0}])
    condition = build_dashboard_data(path)["conditions"][0]
    assert condition["success"] is True
    assert [frame["step"] for frame in condition["frames"]] == [12, 25, 30]
    assert set(condition["frames"][0]["cameras"]) == {"primary", "secondary", "wrist"}
    assert condition["frames"][0]["image"].startswith("original%20run/")
    assert condition["result"]["steps"] == 30
    assert condition["result"]["supervision"]["recorded_control_step_budget"] == 900
    assert [event["event"] for event in condition["events"]] == [
        "policy_window", "screen", "judgment", "repair"
    ]
    judgment = condition["events"][2]
    assert condition["calls"][judgment["call_index"]]["prompt"] == "Inspect the recorded window"
    assert condition["events"][3]["plan"] == [{"op": "lift", "dz": .05}]


def test_incomplete_shell_rows_and_multiple_episodes_cannot_claim_success(tmp_path):
    directory = tmp_path / "condition"
    directory.mkdir()
    (directory / "results.jsonl").write_text('{"treatment_success": true')
    path = manifest(tmp_path, [{"name": "condition", "status": "running"}])
    value = build_dashboard_data(path)["conditions"][0]
    assert value["success"] is None
    assert any("results.jsonl:1" in warning for warning in value["warnings"])
    row = {"task": "PnPCabToCounter", "treatment_success": True}
    (directory / "results.jsonl").write_text((json.dumps(row) + "\n") * 2)
    with pytest.raises(ValueError, match="multiple results"):
        build_dashboard_data(path)


def test_native_infrastructure_error_overrides_stale_success(tmp_path):
    evidence = tmp_path / "gpt/trajectory/supervision"
    dump(evidence / "result.json", {"termination": "infrastructure_error", "terminal": True,
                                     "success": True, "steps": 3})
    path = manifest(tmp_path, [{"name": "gpt", "status": "failed"}])
    assert build_dashboard_data(path)["conditions"][0]["success"] is None


def test_html_embedded_data_is_escaped_and_artifact_urls_are_relative(tmp_path):
    experiment = tmp_path / "batch"
    sibling = tmp_path / "runs_sibling"
    evidence = sibling / "trajectory/supervision"
    dump(evidence / "observations/step-000005.json", {
        "step": 5, "image": "/old/location/step-000005.jpg", "instruction": "</script><img onerror=evil()>"
    })
    (evidence / "observations/step-000005.jpg").write_bytes(b"actual saved image")
    dump(evidence / "result.json", {"success": False, "terminal": True, "steps": 5})
    dump(sibling / "run.json", {"api_key": "not-for-html", "model": "actual-model"})
    path = manifest(experiment, [{"name": "gpt", "directory": "../runs_sibling", "status": "completed"}],
                    title="</script><img onerror=evil()>")
    output = write_dashboard(path)
    html = output.read_text()
    assert "</script><img onerror=evil()>" not in html
    assert "not-for-html" not in html
    embedded = re.search(r'type="application/json">(.*?)</script>', html, re.S)[1]
    data = json.loads(embedded)
    assert data["title"] == "</script><img onerror=evil()>"
    assert data["conditions"][0]["frames"][0]["image"] == (
        "../runs_sibling/trajectory/supervision/observations/step-000005.jpg"
    )
    assert data["conditions"][0]["success"] is False


def test_compare_cli_generates_without_services(tmp_path):
    from openrsi.cli.analysis_commands import report

    path = manifest(tmp_path, [{"name": "qwen", "status": "waiting_for_service"}])
    assert report(["supervision-compare", "--manifest", str(path)]) == 0
    assert (tmp_path / "index.html").is_file()


@pytest.mark.parametrize("status", ["infrastructure_error", "interrupted", "waiting_for_service", "protocol_invalid"])
def test_nonfinal_status_cannot_use_stale_treatment_score(tmp_path, status):
    directory = tmp_path / "condition"
    directory.mkdir()
    (directory / "results.jsonl").write_text(json.dumps({"treatment_success": False}) + "\n")
    path = manifest(tmp_path, [{"name": "condition", "status": status}])
    assert build_dashboard_data(path)["conditions"][0]["success"] is None


def test_protocol_invalid_native_result_is_unscored_and_labeled(tmp_path):
    evidence = tmp_path / "condition/trajectory/supervision"
    dump(evidence / "result.json", {"success": False, "terminal": True})
    path = manifest(tmp_path, [{"name": "condition", "status": "protocol_invalid"}])
    condition = build_dashboard_data(path)["conditions"][0]
    assert condition["success"] is None
    assert condition["status"] == "protocol_invalid"
    assert "协议不符（不计分）" in write_dashboard(path).read_text()


def test_codex_screen_retries_are_counted_once_each_with_actual_prompts(tmp_path):
    cell = tmp_path / "condition/lane0/jd-task_s500_ep0"
    window = cell / "w1"
    window.mkdir(parents=True)
    (window / "wam_montage.png").write_bytes(b"recorded image")
    (window / "telemetry.txt").write_text("Policy steps used so far: 25 of 900")
    for index in (1, 2):
        directory = cell / f"screen_w1_codex/attempt-{index:02d}-unique"
        dump(directory / "call.json", {"model": "gpt-6-astra", "usage": {"input_tokens": 10},
                                       "images": ["data:image/png;base64,omitted"]})
        dump(directory / "output.json", {"text": f"RISK {index}\nWHY Recorded reply"})
        (directory / "prompt.txt").write_text(f"Actual input {index}")
        (directory / "image-000.png").write_bytes(b"actual input image")
    dump(cell / "screen_w1.json", {"risk": 2, "flag": False})
    path = manifest(tmp_path, [{"name": "condition", "status": "running"}])
    condition = build_dashboard_data(path)["conditions"][0]
    assert condition["result"]["review_calls"] == 2
    assert condition["result"]["screen_calls"] == 2
    assert condition["calls"][1]["prompt"] == "Actual input 2"
    assert condition["events"][-1]["call_index"] == 1
    assert "data:image" not in json.dumps(condition)
