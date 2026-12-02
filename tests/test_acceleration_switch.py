"""Selection, resume and model lifetime checks without models or simulators."""

import json
import sys
import threading
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from robouse_rsi.cli.commands.acceleration import evaluate
from robouse_rsi.evaluation.comparison import acceleration


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))
    return path


def _configuration(tmp_path, **overrides):
    data = tmp_path / "data"
    cases = [{"task": "stack_bowls", "seed": 0, "layout": i} for i in range(3)]
    for case in cases:
        _save(data / f"Assets/Eval_Layout/RoboDojo/arx_x5/0/stack_bowls_{case['layout']}.json", {})
    config = {
        "version": 1,
        "output": str(tmp_path / "output"),
        "methods": ["roboicl"],
        "cases": cases,
        "workers": 2,
        "policy_workers": 2,
        "sam3_workers": 1,
        "machine": {
            "controller_python": sys.executable,
            "sim_python": sys.executable,
            "policy_python": sys.executable,
            "data_root": str(data),
        },
        **overrides,
    }
    return _save(tmp_path / "evaluation.json", config)


def test_cli_explicit_switch_and_output_override_configuration(tmp_path, monkeypatch):
    path = _configuration(tmp_path, acceleration="off")
    received = []
    monkeypatch.setattr(
        acceleration, "run", lambda config, **kw: received.append((config, kw)) or 0
    )
    output = tmp_path / "new-output"

    assert evaluate(["--config", str(path), "--acceleration", "on", "--output", str(output)]) == 0

    config, options = received.pop()
    assert config["acceleration"] == "on"
    assert config["output"] == str(output.resolve())
    assert options == {"resume": False}
    assert json.loads(path.read_text())["acceleration"] == "off"
    assert not output.exists()


@pytest.mark.parametrize("selection", ["on", "off", "compare"])
def test_cli_omitted_switch_preserves_configuration(tmp_path, monkeypatch, selection):
    path = _configuration(tmp_path, acceleration=selection)
    received = []
    monkeypatch.setattr(acceleration, "run", lambda config, **kw: received.append(config) or 0)

    assert evaluate(["--config", str(path)]) == 0
    assert received[0]["acceleration"] == selection


def test_old_configuration_defaults_to_compare(tmp_path):
    config = acceleration.load_config(_configuration(tmp_path))
    assert config["acceleration"] == "compare"


@pytest.mark.parametrize(
    "option",
    [
        ["--acceleration", "on"],
        ["--acceleration", "off"],
        ["--acceleration", "compare"],
        ["--output", "other-output"],
        ["--dry-run"],
        ["--resume"],
    ],
)
def test_report_rejects_run_options_before_reading_or_writing(tmp_path, monkeypatch, option):
    def unexpected(*args, **kwargs):
        pytest.fail("Conflicting --report options must fail before loading a report or run")

    monkeypatch.setattr(acceleration, "report", unexpected)
    monkeypatch.setattr(acceleration, "run", unexpected)
    with pytest.raises(SystemExit) as error:
        evaluate(["--report", str(tmp_path / "missing"), *option])
    assert error.value.code == 2
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("selection", [True, False, None, 0, 1, [], {}, "", "enabled", "OFF"])
def test_config_rejects_nonstring_or_unknown_switch(tmp_path, selection):
    with pytest.raises(ValueError, match="acceleration"):
        acceleration.load_config(_configuration(tmp_path, acceleration=selection))


def test_cli_dry_run_prints_effective_switch_and_output_without_running(
    tmp_path, monkeypatch, capsys
):
    path = _configuration(tmp_path, acceleration="off")
    preflight_calls = []
    monkeypatch.setattr(
        "robouse_rsi.evaluation.comparison.preflight.check_runtime_dependencies",
        lambda machine, methods: preflight_calls.append((machine, methods)) or [],
    )
    monkeypatch.setattr(
        acceleration, "run", lambda *_a, **_kw: pytest.fail("Dry run launched evaluation")
    )
    output = tmp_path / "dry-output"

    assert (
        evaluate(
            ["--config", str(path), "--dry-run", "--acceleration", "on", "--output", str(output)]
        )
        == 0
    )

    config = json.loads(capsys.readouterr().out)
    assert config["acceleration"] == "on"
    assert config["output"] == str(output.resolve())
    assert len(preflight_calls) == 1
    assert not output.exists()


@pytest.fixture
def fake_native_runtime(monkeypatch):
    """Use the actual Kit queue, case runner and result collector with inert services."""
    pytest.importorskip("roboscope_kit")
    observed = SimpleNamespace(
        policies=[],
        preparations=[],
        process_count=0,
        active=0,
        max_active=0,
        error=False,
        barrier=None,
        guard=threading.Lock(),
    )
    monkeypatch.setattr(
        "robouse_rsi.evaluation.comparison.preflight.check_runtime_dependencies", lambda *_: []
    )
    monkeypatch.setattr(
        acceleration.importlib.metadata, "version", lambda _: acceleration.KIT_VERSION
    )

    @contextmanager
    def fake_policy(config, directory, stop):
        with observed.guard:
            observed.policies.append(directory)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "metrics.jsonl").write_text(
            json.dumps({"event": "model_load", "elapsed_s": 0.1}) + "\n"
        )
        yield str(directory / "mock-policy.sock")

    def fake_prepare(method, **options):
        with observed.guard:
            observed.preparations.append({"method": method, **options})
        directory = options["directory"]
        directory.mkdir(parents=True)
        result = directory / "results"
        # A valid task failure is still a completed episode. A native error is not.
        _save(
            result / "_result.json",
            {
                "eval_time": 1,
                "details": {
                    "0": {
                        "layout_id": options["layout"],
                        "success": False,
                        "execution_status": "error" if observed.error else "completed",
                        "executed_steps": 7,
                    }
                },
            },
        )
        return {"command": ["mock-episode"], "results_root": str(result), "services": []}

    @contextmanager
    def fake_process(command, log_path, **kwargs):
        assert command == ["mock-episode"]
        with observed.guard:
            observed.process_count += 1
            ordinal = observed.process_count
            observed.active += 1
            observed.max_active = max(observed.max_active, observed.active)
        try:
            if observed.barrier is not None and ordinal <= observed.barrier.parties:
                observed.barrier.wait(timeout=5)
            yield SimpleNamespace(pid=10000 + ordinal, returncode=0, poll=lambda: 0)
        finally:
            with observed.guard:
                observed.active -= 1

    monkeypatch.setattr(acceleration, "_policy", fake_policy)
    monkeypatch.setattr(acceleration, "_process", fake_process)
    monkeypatch.setattr(
        "robouse_rsi.evaluation.comparison.acceleration_cases.prepare_case", fake_prepare
    )
    return observed


def _runtime_configuration(tmp_path, selection="compare", method="spotter", **options):
    config = acceleration.load_config(_configuration(tmp_path, acceleration=selection, **options))
    config["methods"] = [method]
    config["policy"] = {"model": "mock"}
    return config


@pytest.mark.parametrize(
    "selection,mode,model_loads",
    [
        ("on", "accelerated", 1),
        ("off", "baseline", 3),
    ],
)
def test_single_mode_runs_only_selected_arm_and_preserves_model_lifetime(
    tmp_path,
    fake_native_runtime,
    selection,
    mode,
    model_loads,
):
    config = _runtime_configuration(tmp_path, selection)
    if selection == "on":
        fake_native_runtime.barrier = threading.Barrier(2)

    assert acceleration.run(config) == 0

    output = Path(config["output"])
    result = acceleration.report(output)
    assert json.loads((output / "status.json").read_text())["status"] == "completed"
    assert result["acceleration"] == selection
    assert result["requested_modes"] == [mode]
    assert len(result["phases"]) == 1
    phase = result["phases"][0]
    assert phase["mode"] == mode
    assert phase["completed_cases"] == 3
    assert phase["execution_errors"] == 0
    assert phase["successes"] == 0
    assert phase["policy_timing"]["model_loads"] == model_loads
    comparison = result["comparisons"][0]
    assert "single_mode_run" in comparison["comparison_notes"]
    assert comparison["comparable"] is False
    assert comparison["speedup"] is None
    assert comparison["time_reduction_percent"] is None
    assert len(fake_native_runtime.policies) == model_loads
    assert fake_native_runtime.process_count == 3
    assert fake_native_runtime.max_active == (2 if selection == "on" else 1)
    prepared = fake_native_runtime.preparations
    assert Counter(item["layout"] for item in prepared) == Counter({0: 1, 1: 1, 2: 1})
    assert {item["mode"] for item in prepared} == {mode}
    assert len({item["socket_path"] for item in prepared}) == model_loads


@pytest.mark.parametrize("selection", ["on", "off"])
def test_single_mode_execution_error_returns_failure(tmp_path, fake_native_runtime, selection):
    config = _runtime_configuration(tmp_path, selection)
    fake_native_runtime.error = True

    assert acceleration.run(config) == 1

    output = Path(config["output"])
    result = acceleration.report(output)
    assert json.loads((output / "status.json").read_text())["status"] == "completed_with_errors"
    assert result["summary"]["completed_cases"] == 0
    assert result["summary"]["execution_errors"] == 3
    assert result["comparisons"][0]["speedup"] is None
    assert "execution_errors" in result["comparisons"][0]["comparison_notes"]


@pytest.mark.parametrize(
    "method,workers,policy_workers,sam3_workers,expected",
    [
        ("spotter", 3, 1, 3, 1),
        ("spotter", 3, 2, 3, 2),
        ("rpent", 3, 3, 1, 1),
        ("rpent", 3, 1, 2, 1),
        ("hexashell", 3, 3, 1, 1),
        ("roboprobe", 10, 1, 1, 3),
    ],
)
def test_accelerated_worker_count_respects_gpu_limits_and_available_cases(
    tmp_path,
    fake_native_runtime,
    method,
    workers,
    policy_workers,
    sam3_workers,
    expected,
):
    config = _runtime_configuration(
        tmp_path,
        "on",
        method,
        workers=workers,
        policy_workers=policy_workers,
        sam3_workers=sam3_workers,
    )
    if expected > 1:
        fake_native_runtime.barrier = threading.Barrier(expected)

    assert acceleration.run(config) == 0

    phase = acceleration.report(config["output"])["phases"][0]
    assert phase["workers"] == expected
    assert fake_native_runtime.max_active == expected
    assert fake_native_runtime.process_count == 3


def test_resume_legacy_snapshot_defaults_to_compare_and_keeps_speedup_disabled(
    tmp_path, fake_native_runtime
):
    config = _runtime_configuration(tmp_path)
    legacy = {key: value for key, value in config.items() if key != "acceleration"}
    output = Path(config["output"])
    _save(output / "config.json", legacy)

    assert acceleration.run(config, resume=True) == 0

    result = acceleration.report(output)
    assert result["acceleration"] == "compare"
    assert result["requested_modes"] == ["baseline", "accelerated"]
    assert {phase["mode"] for phase in result["phases"]} == {"baseline", "accelerated"}
    assert result["summary"]["completed_cases"] == 6
    assert result["comparisons"][0]["speedup"] is None
    assert result["comparisons"][0]["comparable"] is False


@pytest.mark.parametrize(
    "old,new",
    [
        ("on", "off"),
        ("off", "on"),
        ("compare", "on"),
        ("off", "compare"),
    ],
)
def test_resume_rejects_changed_acceleration_before_starting_cases(
    tmp_path, fake_native_runtime, old, new
):
    config = _runtime_configuration(tmp_path, new)
    output = Path(config["output"])
    _save(output / "config.json", {**config, "acceleration": old})

    with pytest.raises(ValueError, match="identical configuration"):
        acceleration.run(config, resume=True)

    assert not fake_native_runtime.preparations
    assert not fake_native_runtime.policies
    assert json.loads((output / "config.json").read_text())["acceleration"] == old
