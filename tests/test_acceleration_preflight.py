"""Dependency faults are detected before claiming an evaluation episode."""

import json
import subprocess
from types import SimpleNamespace

from robouse_rsi.evaluation.comparison.acceleration_cases import METHODS, prepare_case
from robouse_rsi.evaluation.comparison.preflight import check_runtime_dependencies


def machine(tmp_path):
    root = tmp_path / "benchmark"
    (root / "env").mkdir(parents=True)
    (root / "env/global_configs.py").write_text("")
    (root / "third_party/IsaacLab/source/isaaclab").mkdir(parents=True)
    base = tmp_path / "base-python"
    base.write_text("placeholder")
    value = {"benchmark_root": str(root), "data_root": str(tmp_path / "assets")}
    for role in ("sim_python", "policy_python"):
        path = tmp_path / role / "bin/python"
        path.parent.mkdir(parents=True)
        path.symlink_to(base)
        value[role] = str(path)
    ffmpeg = tmp_path / "sim_python/bin/ffmpeg"
    ffmpeg.write_text("#!/bin/sh\nexit 0\n")
    ffmpeg.chmod(0o755)
    return value


def test_missing_benchmark_source_stops_before_interpreter_probe(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("No process should start for missing benchmark source")

    monkeypatch.setattr(subprocess, "run", forbidden)
    errors = check_runtime_dependencies({"benchmark_root": str(tmp_path / "missing")}, ["roboicl"])
    assert len([error for error in errors if "path" in error]) == 2
    assert all(error["error_type"] == "FileNotFoundError" for error in errors)


def test_eight_methods_probe_interpreter_symlinks_and_runtime_imports(tmp_path, monkeypatch):
    settings = machine(tmp_path)
    seen = []

    def probe(command, **kwargs):
        seen.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="ROBOUSE_RSI_IMPORT_PREFLIGHT=[]\n", stderr="")

    monkeypatch.setattr(subprocess, "run", probe)
    assert check_runtime_dependencies(settings, METHODS) == []
    assert [command[0] for command, _ in seen] == [
        settings["sim_python"],
        settings["policy_python"],
    ]
    for _, kwargs in seen:
        assert kwargs["env"]["ROBODOJO_ROOT"] == settings["benchmark_root"]
        assert kwargs["env"]["CUDA_VISIBLE_DEVICES"] == ""
        assert kwargs["env"]["JAX_PLATFORMS"] == "cpu"
    simulator, policy = [json.loads(kwargs["input"]) for _, kwargs in seen]
    assert simulator["discover"] == ["isaaclab", "isaacsim"]
    assert "h5py" in policy["imports"]
    assert "httpx" in policy["imports"]
    assert "robouse_rsi.execution.code.cells.episode" in policy["imports"]
    assert "rlinf.models.embodiment.openpi" in policy["imports"]
    assert policy["check_robot_geometry"] is True
    assert simulator["check_robot_geometry"] is False


def test_missing_transitive_import_names_affected_environment(tmp_path, monkeypatch):
    settings = machine(tmp_path)

    def probe(command, **kwargs):
        errors = (
            []
            if command[0] == settings["sim_python"]
            else [
                {
                    "module": "robouse_rsi.methods.robo_icl.policy",
                    "missing_module": "h5py",
                    "error_type": "ModuleNotFoundError",
                    "error": "No module named h5py",
                }
            ]
        )
        return SimpleNamespace(
            returncode=0, stdout="ROBOUSE_RSI_IMPORT_PREFLIGHT=" + json.dumps(errors), stderr=""
        )

    monkeypatch.setattr(subprocess, "run", probe)
    errors = check_runtime_dependencies(settings, ["roboicl"])
    assert len(errors) == 1
    assert errors[0]["role"] == "policy_python"
    assert errors[0]["missing_module"] == "h5py"
    assert errors[0]["methods"] == ["roboicl"]


def test_probe_timeout_is_reported_as_dependency_failure(tmp_path, monkeypatch):
    settings = machine(tmp_path)

    def probe(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 45)

    monkeypatch.setattr(subprocess, "run", probe)
    errors = check_runtime_dependencies(settings, ["roboprobe"])
    assert len(errors) == 1
    assert errors[0]["error_type"] == "TimeoutExpired"


def test_missing_ffmpeg_fails_before_claiming_any_episode(tmp_path, monkeypatch):
    settings = machine(tmp_path)
    monkeypatch.setattr(
        "robouse_rsi.evaluation.comparison.preflight.shutil.which", lambda *args, **kwargs: None
    )
    errors = check_runtime_dependencies(settings, ["roboicl"])
    assert len(errors) == 1
    assert errors[0]["executable"] == "ffmpeg"


def test_prepared_case_exports_source_root_and_synchronous_rendering(tmp_path):
    settings = machine(tmp_path)
    for mode in ("baseline", "accelerated"):
        result = prepare_case(
            "roboicl",
            mode=mode,
            directory=tmp_path / mode,
            task="stack_bowls",
            seed=0,
            layout=0,
            max_steps=60,
            socket_path="",
            worker_id=0,
            machine=settings,
        )
        assert result["env"]["ROBODOJO_ROOT"] == settings["benchmark_root"]
        assert str(tmp_path / "sim_python/bin") in result["env"]["PATH"]
        kit_args = result["recipe"]["options"]["kit_args"]
        assert "--/app/renderer/waitIdle=true" in kit_args
        assert "--/app/hydraEngine/waitIdle=true" in kit_args
        assert "--/app/updateOrder/checkForHydraRenderComplete=1000" in kit_args
