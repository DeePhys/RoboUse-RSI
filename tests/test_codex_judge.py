"""Exercise persistent supervision judging without calling a model."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from robouse_rsi.cli.main import main
from robouse_rsi.integrations.providers import codex_judge


@pytest.fixture
def judge(tmp_path, monkeypatch):
    demo = tmp_path / "demo image.png"
    live = tmp_path / "live.png"
    Image.new("RGB", (8, 8), "red").save(demo)
    Image.new("RGB", (8, 8), "blue").save(live)
    prompt = tmp_path / "prompt.txt"
    prompt.write_text(f"Worked example [[IMAGE:{demo}]]\nJudge the new observation.")
    state = {
        "calls": [],
        "demo": demo,
        "live": live,
        "prompt": prompt,
        "records": [
            {"type": "thread.started", "thread_id": "thread-123"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 1000,
                    "cached_input_tokens": 600,
                    "output_tokens": 30,
                },
            },
        ],
    }

    def run(command, **kwargs):
        state["calls"].append((command, kwargs))
        Path(command[command.index("-o") + 1]).write_text('{"verdict": "ok"}')
        kwargs["stdout"].write("\n".join(json.dumps(r) for r in state["records"]) + "\n")
        return SimpleNamespace(returncode=state.get("returncode", 0))

    monkeypatch.setattr(codex_judge.shutil, "which", lambda _: "/test/codex")
    monkeypatch.setattr(codex_judge.subprocess, "run", run)
    return state


def invoke(judge, path, *, resume=None):
    args = [
        "judge-api",
        "codex",
        "--prompt",
        str(judge["prompt"]),
        "--out",
        str(path),
        "--image",
        str(judge["live"]),
        "--model",
        "gpt-6-astra",
        "--effort",
        "medium",
    ]
    if resume:
        args += ["--resume", resume]
    return main(args)


def test_three_turns_keep_session_attach_images_and_measure_usage(judge, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-key")
    session = None
    totals = [(24000, 0, 100), (53000, 20000, 250), (85000, 45000, 450)]
    per_turn = [(24000, 0, 100), (29000, 20000, 150), (32000, 25000, 200)]
    for index in range(3):
        total_input, total_cached, total_output = totals[index]
        input_tokens, cached, output_tokens = per_turn[index]
        judge["records"][-1]["usage"] = {
            "input_tokens": total_input,
            "cached_input_tokens": total_cached,
            "output_tokens": total_output,
        }
        if index:
            judge["prompt"].write_text(
                "Review the latest observation using our previous conversation."
            )
        output = tmp_path / f"turn-{index}.json"
        assert invoke(judge, output, resume=session) == 0
        result = json.loads(output.read_text())
        session = result["session_id"]
        assert session == "thread-123"
        assert json.loads(result["result"])["verdict"] == "ok"
        assert result["usage"] == {
            "input_tokens": input_tokens - cached,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": cached,
            "output_tokens": output_tokens,
        }
        assert result["duration_ms"] >= 0
        metadata = json.loads(output.with_suffix(".call.json").read_text())
        expected = [str(judge["demo"]), str(judge["live"])] if index == 0 else [str(judge["live"])]
        assert metadata["images"] == expected
        assert metadata["usage"]["input_tokens"] == input_tokens
        assert metadata["usage"]["cached_input_tokens"] == cached
        assert metadata["usage_cumulative"] == judge["records"][-1]["usage"]
        assert metadata["usage_scope"] == "turn"
        assert metadata["usage_source"] == "cumulative_difference"
        if index:
            assert metadata["previous_usage_cumulative"]["input_tokens"] == totals[index - 1][0]
        else:
            assert metadata["previous_usage_cumulative"] is None
        command, kwargs = judge["calls"][-1]
        assert [command[i + 1] for i, value in enumerate(command) if value == "-i"] == expected
        assert "--ignore-user-config" in command
        assert "--ephemeral" not in command
        assert "--dangerously-bypass-approvals-and-sandbox" not in command
        assert 'web_search="disabled"' in command
        assert set(codex_judge.DISABLED_TOOLS) <= {
            command[i + 1] for i, value in enumerate(command) if value == "--disable"
        }
        assert "OPENAI_API_KEY" not in kwargs["env"]
        if index == 0:
            assert command[command.index("-s") + 1] == "read-only"
            assert "Attached example image 1" in kwargs["input"]
        else:
            assert command[1:3] == ["exec", "resume"]
            assert 'sandbox_mode="read-only"' in command
            assert command[-2:] == [session, "-"]
            assert "-s" not in command and "-C" not in command
    assert len(judge["calls"]) == 3


def test_new_session_after_compaction_starts_with_its_own_usage(judge, tmp_path):
    assert invoke(judge, tmp_path / "before.json") == 0
    judge["records"][0]["thread_id"] = "new-thread"
    judge["records"][-1]["usage"] = {
        "input_tokens": 500,
        "cached_input_tokens": 100,
        "output_tokens": 10,
    }
    output = tmp_path / "after.json"
    assert invoke(judge, output) == 0
    result = json.loads(output.read_text())
    assert result["session_id"] == "new-thread"
    assert result["usage"]["input_tokens"] == 400
    assert result["usage"]["cache_read_input_tokens"] == 100
    assert result["usage"]["output_tokens"] == 10
    assert len(list(tmp_path.glob(".codex-usage-*.json"))) == 2


def test_recorded_four_turn_totals_do_not_trigger_early_compaction(judge, tmp_path):
    totals = [
        (24265, 0, 110),
        (53456, 24192, 264),
        (85742, 53504, 352),
        (120957, 85760, 412),
    ]
    expected_inputs = [24265, 29191, 32286, 35215]
    for index, (input_tokens, cached, output_tokens) in enumerate(totals):
        judge["records"][-1]["usage"] = {
            "input_tokens": input_tokens,
            "cached_input_tokens": cached,
            "output_tokens": output_tokens,
        }
        output = tmp_path / f"recorded-{index}.json"
        assert invoke(judge, output, resume="thread-123" if index else None) == 0
        usage = json.loads(output.read_text())["usage"]
        context = sum(
            usage[key]
            for key in (
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
        )
        assert context == expected_inputs[index]
        assert context < 110000
    assert totals[-1][0] > 110000


def test_resume_without_previous_usage_fails_before_model_call(judge, tmp_path):
    output = tmp_path / "missing-counter.json"
    assert invoke(judge, output, resume="thread-123") != 0
    assert not judge["calls"]
    assert "previous cumulative usage" in json.loads(output.read_text())["error"]


@pytest.mark.parametrize(
    "bad_total",
    [
        {"input_tokens": 999, "cached_input_tokens": 600, "output_tokens": 40},
        {"input_tokens": 1100, "cached_input_tokens": 800, "output_tokens": 40},
        {"input_tokens": 1100, "cached_input_tokens": 500, "output_tokens": 40},
        {"input_tokens": 1100, "cached_input_tokens": 600, "output_tokens": 29},
    ],
)
def test_invalid_cumulative_differences_fail_without_advancing_counter(judge, tmp_path, bad_total):
    assert invoke(judge, tmp_path / "first.json") == 0
    counter = next(tmp_path.glob(".codex-usage-*.json"))
    baseline = counter.read_text()
    judge["records"][-1]["usage"] = bad_total
    output = tmp_path / "bad-counter.json"
    assert invoke(judge, output, resume="thread-123") != 0
    assert counter.read_text() == baseline
    assert "usage" not in json.loads(output.read_text())


def test_legacy_examples_attach_in_prompt_order_without_duplicates(judge, tmp_path):
    text = (
        f"Before (example picture, open it: {judge['demo']})\n"
        f"After [[IMAGE:{judge['live']}]]\n"
        f"Reminder [[IMAGE:{judge['demo']}]]"
    )
    prepared, images = codex_judge.prepare_prompt(
        text, directory=tmp_path, image=str(judge["live"])
    )
    assert images == [str(judge["demo"]), str(judge["live"])]
    assert prepared.count("Attached example image 1") == 2
    assert "Current observation: attached image 2" in prepared
    assert "open it:" not in prepared and "[[IMAGE:" not in prepared


@pytest.mark.parametrize("marker", ["[[IMAGE:{path}]]", "(example picture, open it: {path})"])
def test_missing_example_stops_before_any_model_call(judge, tmp_path, marker):
    judge["prompt"].write_text(marker.format(path=tmp_path / "missing.png"))
    output = tmp_path / "failed.json"
    assert invoke(judge, output) != 0
    assert not judge["calls"]
    result = json.loads(output.read_text())
    assert "missing.png" in result["error"]
    assert json.loads(result["result"])["type"] == "error"
    assert json.loads(output.with_suffix(".call.json").read_text())["status"] == "error"


@pytest.mark.parametrize("failure", ["tool", "incomplete", "usage", "error", "exit", "session"])
def test_transport_failures_never_become_judge_verdicts(judge, tmp_path, failure):
    if failure == "tool":
        judge["records"].insert(
            2, {"type": "item.completed", "item": {"type": "command_execution"}}
        )
    elif failure == "incomplete":
        judge["records"].append({"type": "turn.started"})
    elif failure == "usage":
        judge["records"][-1]["usage"] = {}
    elif failure == "error":
        judge["records"].append({"type": "error", "message": "at capacity"})
    elif failure == "exit":
        judge["returncode"] = 1
    elif failure == "session":
        assert invoke(judge, tmp_path / "first.json") == 0
        judge["records"][0]["thread_id"] = "different-thread"
    output = tmp_path / "failed.json"
    assert invoke(judge, output, resume="thread-123" if failure == "session" else None) != 0
    result = json.loads(output.read_text())
    assert result["error"]
    assert json.loads(result["result"])["type"] == "error"
    assert "usage" not in result


def test_recover_saved_completed_transport_fallback_without_new_request(judge, tmp_path):
    assert invoke(judge, tmp_path / "first.json") == 0
    counter = next(tmp_path.glob(".codex-usage-*.json"))
    baseline = counter.read_text()
    notice = {
        "type": "error",
        "message": "Reconnecting... 5/5 (stream disconnected before completion: websocket closed by server before response.completed)",
    }
    judge["records"].insert(2, notice)
    judge["records"][-2]["item"]["text"] = '{"verdict": "ok"}'
    judge["records"][-1]["usage"] = {
        "input_tokens": 2000,
        "cached_input_tokens": 1200,
        "output_tokens": 60,
    }
    output = tmp_path / "judge_w15.json"
    assert invoke(judge, output, resume="thread-123") == 0
    metadata_path = output.with_suffix(".call.json")
    metadata = json.loads(metadata_path.read_text())
    metadata.update(status="error", error="RuntimeError: " + json.dumps(notice), duration_ms=55569)
    metadata_path.write_text(json.dumps(metadata))
    output.write_text(json.dumps({"error": metadata["error"], "duration_ms": 55569}))
    counter.write_text(baseline)
    originals = {
        suffix: output.with_suffix(suffix).read_bytes()
        for suffix in (".jsonl", ".out", ".prompt.txt")
    }
    count = len(judge["calls"])
    assert invoke(judge, output) == 0  # The shell cleared SID before retrying this same output.
    assert len(judge["calls"]) == count
    record = json.loads(output.read_text())
    recovered = json.loads(metadata_path.read_text())
    assert record["session_id"] == recovered["resume"] == "thread-123"
    assert record["duration_ms"] == recovered["duration_ms"] == 55569
    assert record["usage"]["input_tokens"] == 400
    assert record["usage"]["cache_read_input_tokens"] == 600
    assert recovered["usage"]["input_tokens"] == 1000
    assert recovered["recovery"]["new_model_call"] is False
    assert recovered["recovery"]["kind"] == "recovered_completed_attempt"
    archive = Path(recovered["recovery"]["archive_directory"])
    assert json.loads((archive / metadata_path.name).read_text())["status"] == "error"
    for suffix, data in originals.items():
        path = output.with_suffix(suffix)
        assert path.read_bytes() == (archive / path.name).read_bytes() == data
    assert json.loads(counter.read_text())["usage_cumulative"]["input_tokens"] == 2000


def test_transport_notice_after_completion_is_not_accepted(judge, tmp_path):
    judge["records"].append(
        {
            "type": "error",
            "message": "Reconnecting... 5/5 (stream disconnected before completion: websocket closed by server before response.completed)",
        }
    )
    assert invoke(judge, tmp_path / "failed.json") != 0
