"""Observable launch boundaries and native result validation for the official baselines."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from robouse_rsi.cli.main import main
from robouse_rsi.runtime.launch import libero_reference as libero


def options(tmp_path, method="pyrualean", **changes):
    values = {
        "root": tmp_path / "sources",
        "output": tmp_path / "out",
        "method": method,
        "python": Path(sys.executable),
        "sim_python": Path(sys.executable),
        "sim_env": None,
        "task": 3,
        "seed": 2,
        "gpu": 0,
        "action": "run",
        "runtime": "openai",
        "model": "test-model",
        "reasoning": "high",
        "api_base": "http://127.0.0.1:9999/v1",
        "api_key_env": "TEST_MODEL_KEY",
        "max_turns": 40,
        "budget_s": 7200,
        "max_steps": None,
        "skills": False,
        "vla_endpoint": None,
        "sam3_endpoint": None,
        "sam3_url": "",
        "dry_run": False,
    }
    values.update(changes)
    return argparse.Namespace(**values)


@pytest.mark.parametrize("method", ["pyrualean", "hexashell"])
def test_official_commands_use_swap_suite_and_frozen_sources(tmp_path, monkeypatch, method):
    monkeypatch.setenv("TEST_MODEL_KEY", "private-value")
    monkeypatch.setenv("PYTHONPATH", "/wrong/editable/install")
    monkeypatch.setenv("HEXASHELL_SKILLS", "true")
    args = options(tmp_path, method)
    command, env = libero.launch_command(args, libero.specification())
    assert "private-value" not in " ".join(command)
    assert "/wrong/editable/install" not in env["PYTHONPATH"]
    assert "HEXASHELL_SKILLS" not in env
    assert env["LIBERO_TYPE"] == "pro"
    if method == "pyrualean":
        assert command[command.index("--suite") + 1] == "libero_10_swap"
        assert command[command.index("--max-episode-steps") + 1] == "10000"
        assert "PyRUA-Lean/src" in env["PYTHONPATH"]
    else:
        assert command[command.index("--task") + 1] == "libero_10_swap_t3"
        assert "skills=False" in command
        assert "api_key_file=" in command
        assert env["OPENAI_API_KEY"] == "private-value"


@pytest.mark.parametrize(
    "method,record",
    [
        ("pyrualean", {"status": "completed", "environment_success": False}),
        ("pyrualean", {"status": "malformed", "environment_success": False}),
        ("hexashell", {"end": "finish", "success": False, "verdict": {"success": False}}),
    ],
)
def test_model_finish_and_process_success_are_not_task_success(tmp_path, method, record):
    episode = tmp_path / "episode"
    if method == "hexashell":
        episode /= "task-timestamp"
    episode.mkdir(parents=True)
    (episode / "result.json").write_text(json.dumps(record))
    assert libero.native_result(tmp_path, method)["success"] is False


@pytest.mark.parametrize(
    "method,record",
    [
        ("pyrualean", {"status": "boot_error", "environment_success": False}),
        ("pyrualean", {"status": "completed"}),
        ("pyrualean", {"status": "planner_error", "environment_success": False}),
        ("hexashell", {"end": "finish", "success": True}),
        ("hexashell", {"end": "gateway_error", "success": False, "verdict": {"success": False}}),
        ("hexashell", {"end": "finish", "success": True, "verdict": {"success": False}}),
        ("hexashell", {"end": "finish", "verdict": {"success": False, "failure": "GPU failed"}}),
    ],
)
def test_invalid_native_scores_are_rejected(tmp_path, method, record):
    episode = tmp_path / "episode"
    if method == "hexashell":
        episode /= "task-timestamp"
    episode.mkdir(parents=True)
    (episode / "result.json").write_text(json.dumps(record))
    with pytest.raises(ValueError):
        libero.native_result(tmp_path, method)


def test_source_revision_and_uncommitted_changes_are_rejected(tmp_path, monkeypatch):
    source = tmp_path / "repo"
    source.mkdir()
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    (source / "policy.py").write_text("original\n")
    subprocess.run(["git", "-C", str(source), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(source),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "test source",
        ],
        check=True,
    )
    commit = libero.git(source, "rev-parse", "HEAD")
    spec = {"sources": {"pyrualean": {"path": "repo", "commit": commit}}}
    monkeypatch.setattr(libero, "specification", lambda: spec)
    assert libero.verify(tmp_path) == spec
    (source / "policy.py").write_text("modified\n")
    with pytest.raises(ValueError, match="modified"):
        libero.verify(tmp_path)
    (source / "policy.py").write_text("original\n")
    spec["sources"]["pyrualean"]["commit"] = "0" * 40
    with pytest.raises(ValueError, match="commit"):
        libero.verify(tmp_path)


@pytest.mark.parametrize("method", ["pyrualean", "hexashell"])
def test_native_result_cannot_be_reused_for_another_seed(tmp_path, method):
    episode = tmp_path / "episode"
    row = {"suite": "libero_10_swap", "seed": 7}
    if method == "pyrualean":
        row.update(task=0, status="completed", environment_success=True)
    else:
        episode /= "task-timestamp"
        row.update(
            task="libero_10_swap_t0", end="episode_over", success=True, verdict={"success": True}
        )
    episode.mkdir(parents=True)
    (episode / "result.json").write_text(json.dumps(row))
    with pytest.raises(ValueError, match="different task/seed"):
        libero.native_result(tmp_path, method, task=0, seed=0)


def test_failed_prepare_is_atomic_and_preserves_existing_target(tmp_path, monkeypatch):
    target = tmp_path / "sources"

    def failed_checkout(*args):
        raise RuntimeError("network failed")

    monkeypatch.setattr(libero, "checkout", failed_checkout)
    with pytest.raises(RuntimeError, match="network failed"):
        libero.prepare(target)
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []
    target.mkdir()
    (target / "keep").write_text("user source")
    with pytest.raises(FileExistsError):
        libero.prepare(target)
    assert (target / "keep").read_text() == "user source"


def test_exit_code_and_receipt_survive_runtime_failure(tmp_path, monkeypatch):
    args = options(tmp_path)
    args.root.mkdir()
    monkeypatch.setattr(libero, "verify", lambda root: libero.specification())
    monkeypatch.setattr(
        libero,
        "launch_command",
        lambda *values: ([sys.executable, "-c", "raise SystemExit(7)"], os.environ.copy()),
    )
    assert libero.execute(args) == 7
    assert json.loads((args.output / "baseline.json").read_text())["returncode"] == 7
    with pytest.raises(FileExistsError):
        libero.execute(args)


def test_dry_run_does_not_create_output_and_records_overrides(tmp_path, monkeypatch, capsys):
    args = options(tmp_path, dry_run=True, max_steps=520, max_turns=3, budget_s=60)
    monkeypatch.setattr(libero, "verify", lambda root: libero.specification())
    assert libero.execute(args) == 0
    assert not args.output.exists()
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["protocol"]["max_steps"] == 520
    assert receipt["protocol"]["max_turns"] == 3
    assert receipt["protocol"]["budget_s"] == 60


def test_environment_file_never_executes_shell(tmp_path):
    env_file = tmp_path / "env.sh"
    env_file.write_text('export LIBERO_CONFIG_PATH="/path with spaces/config"\n')
    assert libero.environment_file(env_file) == {"LIBERO_CONFIG_PATH": "/path with spaces/config"}
    env_file.write_text("export BAD=$(touch should-not-exist)\n")
    with pytest.raises(ValueError):
        libero.environment_file(env_file)
    assert not (tmp_path / "should-not-exist").exists()


def test_invalid_options_fail_before_loading_sources(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("invalid options loaded sources")

    monkeypatch.setattr(libero, "verify", forbidden)
    with pytest.raises(ValueError, match="max-steps"):
        libero.execute(options(tmp_path, "hexashell", max_steps=520))
    with pytest.raises(SystemExit) as exc:
        main(["libero-baseline", "run", "--root", str(tmp_path)])
    assert exc.value.code == 2
