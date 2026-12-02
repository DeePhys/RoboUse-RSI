"""Check the original screener rules through the real Codex service boundary offline."""

import json
import subprocess
from pathlib import Path

import pytest

from robouse_rsi.cli.commands.supervision import build_screen_parser
from robouse_rsi.context.assembly.screening import system_prompt
from robouse_rsi.evaluation.runners.screening import run_from_options
from robouse_rsi.integrations.providers import codex_structured


@pytest.fixture
def screen_call(tmp_path, monkeypatch):
    replies, calls = [], []
    monkeypatch.setenv("SCREENER_ENGINE", "codex")
    monkeypatch.delenv("SCREENER_MODEL", raising=False)
    monkeypatch.delenv("SCREEN_TASK_NAME", raising=False)
    monkeypatch.setattr(codex_structured.shutil, "which", lambda _: "/test/codex")

    def run(command, **kwargs):
        calls.append(command)
        directory = Path(command[command.index("-C") + 1])
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        (directory / "output.json").write_text(json.dumps({"text": reply}))
        kwargs["stdout"].write(
            json.dumps(
                {"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 15}}
            )
            + "\n"
        )
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(codex_structured, "_run_process", run)
    picture = tmp_path / "montage.png"
    picture.write_bytes(b"\x89PNG\r\n\x1a\nevidence")
    telemetry = tmp_path / "telemetry.txt"
    telemetry.write_text("Window telemetry")
    output = tmp_path / "screen_w1.json"

    def invoke(task="OpenSingleDoor"):
        args = build_screen_parser().parse_args(
            [
                "--montage",
                str(picture),
                "--telemetry",
                str(telemetry),
                "--task",
                task,
                "--prev-flags",
                "false,true",
                "--out",
                str(output),
            ]
        )
        assert run_from_options(args) == 0
        return json.loads(output.read_text())

    return replies, calls, invoke, telemetry, picture


@pytest.mark.parametrize("risk,flag", [(1, False), (3, True), (8, True)])
def test_codex_preserves_screen_threshold_prompt_and_evidence(screen_call, risk, flag):
    replies, calls, invoke, _, picture = screen_call
    replies.append(f"RISK: {risk}\nWHY: visible progress")
    result = invoke()
    assert result["flag"] is flag and result["risk"] == risk
    assert result["source"] == "screener" and result["rule_hit"] is False
    assert result["engine"] == "codex" and result["model"] == "gpt-6-astra"
    assert result["effort"] == "medium" and result["port"] is None
    assert len(calls) == 1
    directory = Path(result["call_directories"][0])
    assert system_prompt() in (directory / "prompt.txt").read_text()
    assert "FINE, CHECK" in (directory / "prompt.txt").read_text()
    assert (directory / "image-000.png").read_bytes() == picture.read_bytes()
    metadata = json.loads((directory / "call.json").read_text())
    assert metadata["model"] == "gpt-6-astra" and metadata["role"] == "screen"
    transport = json.loads((directory / "screen-transport.json").read_text())
    assert transport["requested_chat_options"]["max_tokens"] == 120
    assert transport["applied_chat_options"] == []


def test_codex_preserves_empty_grasp_rule_even_when_model_scores_low(screen_call):
    replies, _, invoke, telemetry, _ = screen_call
    replies.append("RISK: 1\nWHY: looks normal")
    telemetry.write_text("1 0-10 [0,0,0] [0,0,0] 1 1 5")
    result = invoke(task="PnPCabToCounter")
    assert result["risk"] == 1 and result["rule_hit"] is True and result["flag"] is True


def test_codex_invalid_score_retries_then_fails_closed(screen_call):
    replies, calls, invoke, _, _ = screen_call
    replies.append("RISK: 11\nWHY: invalid")
    result = invoke()
    assert len(calls) == 3
    assert len(result["call_directories"]) == 3
    assert result["source"] == "fail_closed" and result["flag"] is True
    assert result["risk"] is None and result["engine"] == "codex"


def test_qwen_remains_the_default_screen_transport(monkeypatch):
    monkeypatch.delenv("SCREENER_ENGINE", raising=False)
    monkeypatch.delenv("SCREENER_MODEL", raising=False)
    args = build_screen_parser().parse_args(
        ["--montage", "unused.png", "--telemetry", "unused.txt", "--task", "test"]
    )
    assert args.engine == "qwen" and args.model is None
