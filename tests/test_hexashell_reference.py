"""Edition identity, native verdict integrity and isolated-process cleanup."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from robouse_rsi.methods.catalog import describe
from robouse_rsi.runtime.launch import hexashell_reference as reference


def native_record(tmp_path, *, success=False, end="turn_limit", script=""):
    folder = tmp_path / "official" / "case"
    folder.mkdir(parents=True)
    record = {
        "task": "stack_bowls_random",
        "seed": 0,
        "layout": 5,
        "success": success,
        "verdict": {"success": success, "progress": 20},
        "end": end,
        "step": 42,
        "step_limit": 200,
        "finish": {"status": "success"},
        "settings": {"skills": False, "ladder": False, "script": script},
        "card": {"detailed_instruction": True},
    }
    (folder / "result.json").write_text(json.dumps(record))
    return folder / "result.json"


def test_model_success_claim_cannot_replace_a_native_failure(tmp_path):
    native_record(tmp_path)
    result = reference.validate_result(tmp_path, task="stack_bowls_random", seed=0, layout=5)
    assert result["success"] is False
    assert result["steps"] == 42
    assert len(result["result_sha256"]) == 64


@pytest.mark.parametrize(
    "change",
    [
        "identity",
        "missing_verdict",
        "gateway",
        "skills",
        "script",
        "missing_description",
        "missing_perception",
    ],
)
def test_invalid_or_different_protocol_results_cannot_enter_evaluation(tmp_path, change):
    path = native_record(tmp_path)
    data = json.loads(path.read_text())
    if change == "identity":
        data["layout"] = 6
    elif change == "missing_verdict":
        data["verdict"].pop("success")
    elif change == "gateway":
        data["end"] = "gateway_error"
    elif change == "skills":
        data["settings"]["skills"] = True
    elif change == "script":
        data["settings"]["script"] = "development.py"
    elif change == "missing_description":
        data["card"]["detailed_instruction"] = False
    else:
        data["errors"] = ["perception unavailable: service stopped"]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        reference.validate_result(tmp_path, task="stack_bowls_random", seed=0, layout=5)


def test_editions_have_distinct_runners_and_configuration():
    from robouse_rsi.config.method import prepare_method

    standard = prepare_method(describe("hexa_shell_standard").settings_path).config
    preview = prepare_method(describe("hexa_shell_preview").settings_path).config
    assert standard["command"] == "hexashell-standard"
    assert preview["command"] == "hexashell"
    assert standard["options"]["config"] != preview["options"]["config"]
    assert preview["options"]["mode"] == "shell"
    assert "Preview" in describe("hexa_shell_preview").title
    assert "standard" in describe("hexa_shell_standard").title


def test_source_rejects_preview_and_dirty_standard_checkouts(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "source.py").write_text("pass\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "Fixture",
        ],
        cwd=tmp_path,
        check=True,
    )
    with pytest.raises(ValueError, match="requires"):
        reference.source_record(tmp_path)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True).strip()
    monkeypatch.setattr(reference, "STANDARD_COMMIT", sha)
    assert reference.source_record(tmp_path)["edition"] == "standard"
    (tmp_path / "source.py").write_text("changed = True\n")
    with pytest.raises(ValueError, match="clean"):
        reference.source_record(tmp_path)


def test_failed_launch_closes_its_detached_workers_and_preserves_unrelated_process(tmp_path):
    child_pid = tmp_path / "child.pid"
    script = (
        "import subprocess,sys,time,pathlib; "
        'p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"],'
        "start_new_session=True); "
        f"pathlib.Path({str(child_pid)!r}).write_text(str(p.pid));time.sleep(60)"
    )
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        with (tmp_path / "log").open("wb") as log:
            with pytest.raises(RuntimeError, match="test failure"):
                with reference.process(
                    [sys.executable, "-c", script], cwd=tmp_path, env=os.environ.copy(), log=log
                ):
                    deadline = time.monotonic() + 10
                    while not child_pid.exists():
                        assert time.monotonic() < deadline
                        time.sleep(0.01)
                    raise RuntimeError("test failure")
        pid = int(child_pid.read_text())
        deadline = time.monotonic() + 5
        while Path(f"/proc/{pid}/stat").exists():
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            if state == "Z":
                break
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert unrelated.poll() is None
    finally:
        unrelated.terminate()
        unrelated.wait(timeout=5)
