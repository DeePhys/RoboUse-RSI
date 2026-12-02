"""Bounded retries retain evidence and never replay a robot action."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from robouse_rsi.core.services import CallContext, ServiceSpec
from robouse_rsi.integrations.providers import codex_structured as adapter


def test_timeout_retries_same_input_within_total_deadline(monkeypatch, tmp_path):
    now = [100.0]
    calls = []
    evidence = []
    monkeypatch.setattr(adapter.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(adapter, "record_evidence", lambda *args, **kw: evidence.append(kw))

    def run(command, **kwargs):
        calls.append((command, kwargs["input"], kwargs["timeout"]))
        if len(calls) == 1:
            kwargs["stdout"].write('{"type":"turn.started"}\n')
            kwargs["stderr"].write("transport stalled")
            (tmp_path / "output.json").write_text("partial")
            now[0] += 200  # Include time spent terminating the first attempt.
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        assert not (tmp_path / "output.json").exists()
        kwargs["stdout"].write('{"type":"turn.completed"}\n')
        now[0] += 12
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(adapter, "_run_process", run)
    result, attempts = adapter._run_inference(
        ["codex", "exec", "-"],
        prompt="unchanged evidence",
        env={},
        directory=tmp_path,
        timeout=360,
        attempt_timeout=180,
        retries=1,
    )
    assert result.returncode == 0
    assert calls == [
        (["codex", "exec", "-"], "unchanged evidence", 180),
        (["codex", "exec", "-"], "unchanged evidence", 160),
    ]
    assert attempts[0]["usage"] is None and attempts[0]["usage_complete"] is False
    assert attempts[-1]["elapsed_seconds"] == 212
    archive = tmp_path / "attempts/attempt-001"
    assert (archive / "stderr.log").read_text() == "transport stalled"
    assert (archive / "output.json").read_text() == "partial"
    assert "turn.started" in (archive / "events.jsonl").read_text()
    assert json.loads((tmp_path / "attempts.json").read_text()) == attempts
    assert evidence == attempts


def test_exhausted_retry_stays_timeout_not_success(monkeypatch, tmp_path):
    now = [0.0]
    calls = []
    monkeypatch.setattr(adapter.time, "monotonic", lambda: now[0])

    def run(command, **kwargs):
        calls.append(kwargs["timeout"])
        now[0] += kwargs["timeout"]
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(adapter, "_run_process", run)
    with pytest.raises(subprocess.TimeoutExpired):
        adapter._run_inference(
            ["codex"],
            prompt="evidence",
            env={},
            directory=tmp_path,
            timeout=360,
            attempt_timeout=180,
            retries=1,
        )
    assert calls == [180, 180]
    attempts = json.loads((tmp_path / "attempts.json").read_text())
    assert [a["status"] for a in attempts] == ["timeout", "timeout"]
    assert attempts[-1]["elapsed_seconds"] == 360


def test_nonzero_exit_is_not_retried(monkeypatch, tmp_path):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(adapter, "_run_process", run)
    result, attempts = adapter._run_inference(
        ["codex"],
        prompt="evidence",
        env={},
        directory=tmp_path,
        timeout=360,
        attempt_timeout=180,
        retries=1,
    )
    assert result.returncode == 1 and len(calls) == len(attempts) == 1


@pytest.mark.parametrize(
    "options",
    [
        {"timeout": 0},
        {"timeout": float("inf")},
        {"attempt_timeout": float("nan")},
        {"attempt_timeout": -1},
        {"timeout_retries": True},
        {"timeout_retries": -1},
        {"timeout_retries": 4},
        {"timeout_retries": 1.5},
    ],
)
def test_invalid_retry_settings_rejected(options):
    with pytest.raises(ValueError):
        adapter._timeout_settings(options)


def test_default_does_not_enable_retry():
    assert adapter._timeout_settings({}) == (360, 360, 0)


def test_structured_retry_disables_catalog_and_reports_incomplete_usage(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter.shutil, "which", lambda _: "/fake/codex")
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        directory = Path(command[command.index("-C") + 1])
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        (directory / "output.json").write_text('{"text":"observed evidence"}')
        kwargs["stdout"].write(
            json.dumps(
                {
                    "type": "turn.completed",
                    "usage": {"input_tokens": 120, "output_tokens": 8},
                }
            )
            + "\n"
        )
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(adapter, "_run_process", run)
    client = adapter.CodexStructuredAdapter(
        ServiceSpec("codex_structured", {"model": "gpt-6-astra"})
    )
    client.start()
    output = client.call(
        "generate",
        {
            "prompt": "Verify supplied evidence",
            "images": [],
            "schema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        },
        {
            "directory": str(tmp_path / "call"),
            "effort": "medium",
            "timeout": 360,
            "attempt_timeout": 180,
            "timeout_retries": 1,
        },
        CallContext("verifier", "session", "request"),
    )
    assert output == {"text": "observed evidence"}
    assert calls[0] == calls[1]
    disabled = {calls[0][i + 1] for i, value in enumerate(calls[0]) if value == "--disable"}
    assert {"plugins", "remote_plugin", "apps", "shell_tool", "multi_agent"} <= disabled
    metadata = json.loads((tmp_path / "call/call.json").read_text())
    assert metadata["usage_complete"] is False
    assert metadata["usage_scope"] == "completed_attempt"
    assert metadata["usage"] == {"input_tokens": 120, "output_tokens": 8}
    assert len(metadata["attempts"]) == 2


@pytest.mark.skipif(not Path("/proc").is_dir(), reason="Linux process-group regression")
def test_real_timeout_reaps_cli_and_stops_child_before_retry(tmp_path):
    # The first wrapper spawns a long-lived child then stalls. The second one
    # refuses to return success if that child can still execute.
    script = """
import json, pathlib, subprocess, sys, time
root = pathlib.Path(sys.argv[1])
state = root / 'first.json'
if not state.exists():
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    state.write_text(json.dumps({'child': child.pid, 'parent': __import__('os').getpid()}))
    time.sleep(60)
else:
    identities = json.loads(state.read_text())
    for pid in identities.values():
        stat = pathlib.Path('/proc') / str(pid) / 'stat'
        if stat.exists() and stat.read_text().rsplit(')', 1)[1].split()[0] != 'Z':
            raise RuntimeError('Previous attempt is still running')
    (root / 'output.json').write_text('{"text":"completed after cleanup"}')
"""
    result, attempts = adapter._run_inference(
        [sys.executable, "-c", script, str(tmp_path)],
        prompt="unchanged evidence",
        env=os.environ.copy(),
        directory=tmp_path,
        timeout=4,
        attempt_timeout=0.5,
        retries=1,
    )
    assert result.returncode == 0
    assert [attempt["status"] for attempt in attempts] == ["timeout", "exited"]
    identities = json.loads((tmp_path / "first.json").read_text())
    assert not adapter._live_process_group(identities["parent"])
    assert not Path(f"/proc/{identities['parent']}").exists()  # Reaped, not a zombie.
    assert json.loads((tmp_path / "output.json").read_text())["text"] == "completed after cleanup"
    assert attempts[-1]["elapsed_seconds"] < 4
