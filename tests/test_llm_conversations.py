"""LLM presentation groups evidence without fabricating per-decision usage."""

import json

from robouse_rsi.evaluation.records.experiments import events
from robouse_rsi.evaluation.records.live import LiveExperiments, llm_window
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.ui.views.conversations import conversations
from robouse_rsi.ui.views.presentation import EventPresentation


def project(recorder, execution="running"):
    return conversations(
        events(recorder.root, category="llm"), EventPresentation(recorder.root), execution
    )


def test_request_response_usage_become_one_interaction(tmp_path):
    recorder = ExperimentRecorder(tmp_path / "run")
    episode = recorder.episode()
    episode.event(
        "llm",
        "call.started",
        operation_id="request",
        role="screen",
        data={
            "operation": "generate",
            "model": "test-model",
            "input_ref": recorder.blob({"prompt": "check"}),
        },
    )
    before = project(recorder)
    assert len(before["items"]) == 1
    assert before["items"][0]["interaction"]["status"] == "Awaiting response"
    episode.event(
        "llm",
        "request.submitted",
        operation_id="request",
        data={"body": {"messages": ["actual input"]}},
    )
    episode.event(
        "llm",
        "response.received",
        operation_id="request",
        data={
            "body": {"text": "safe"},
            "usage": {
                "prompt_tokens": 80,
                "completion_tokens": 12,
                "prompt_tokens_details": {"cached_tokens": 32},
            },
        },
    )
    episode.event(
        "llm",
        "call.completed",
        operation_id="request",
        data={
            "operation": "generate",
            "duration_ms": 1500,
            "output_ref": recorder.blob({"text": "safe"}),
        },
    )
    after = project(recorder)
    assert len(after["items"]) == 1
    item = after["items"][0]
    assert item["event_id"] == before["items"][0]["event_id"]
    view = item["interaction"]
    assert view["input"] == {"messages": ["actual input"]}
    assert view["output"] == {"text": "safe"}
    assert view["usage"] == {"input_tokens": 80, "output_tokens": 12, "cached_input_tokens": 32}
    assert view["status"] == "Returned" and len(view["sources"]) == 4


def test_native_session_feedback_and_cumulative_tokens_are_not_misassigned(tmp_path):
    recorder = ExperimentRecorder(tmp_path / "run")
    episode = recorder.episode()

    def event(kind, op="first", **data):
        episode.event("llm", kind, operation_id=op, data=data)

    event(
        "call.started",
        operation="next",
        session_id="a",
        input_ref=recorder.blob({"start": {"prompt": "pick"}}),
    )
    event(
        "call.completed",
        operation="next",
        output_ref=recorder.blob({"kind": "call", "id": "tool1", "name": "view_env_state"}),
    )
    event(
        "call.started",
        "second",
        operation="next",
        session_id="a",
        input_ref=recorder.blob({"feedback": [{"id": "tool1", "result": "image"}]}),
    )
    # SDK events all retain the first operation ID; current decision is second.
    event(
        "sdk.event",
        session_id="a",
        method="item/completed",
        payload={"item": {"type": "agentMessage", "text": "I found the target"}},
    )
    for total in [100, 140, 140]:
        event(
            "sdk.event",
            session_id="a",
            method="thread/tokenUsage/updated",
            payload={"token_usage": {"total": {"input_tokens": total, "output_tokens": 20}}},
        )
    event(
        "call.completed",
        "second",
        operation="next",
        output_ref=recorder.blob({"kind": "call", "id": "tool2", "name": "pi0_pick"}),
    )
    event(
        "call.started",
        "finish",
        operation="finish",
        session_id="a",
        input_ref=recorder.blob({"feedback": [{"id": "tool2", "result": "success"}]}),
    )
    event(
        "call.completed", "finish", operation="finish", output_ref=recorder.blob({"closed": True})
    )
    result = project(recorder, "completed")
    first, second = [item["interaction"] for item in result["items"]]
    assert first["messages"] == [] and second["messages"] == ["I found the target"]
    assert (
        first["feedback"][0]["result"] == "image" and second["feedback"][0]["result"] == "success"
    )
    assert first["usage"] is None and second["usage"] is None
    assert result["sessions"][0]["usage"]["input_tokens"] == 140
    assert all(item["status"] == "Returned" for item in [first, second])


def test_incomplete_calls_scoping_and_status_only_events(tmp_path):
    recorder = ExperimentRecorder(tmp_path / "run")
    for identifier in ["a", "b"]:
        episode = recorder.episode(identifier)
        episode.event(
            "llm",
            "call.started",
            operation_id="same-id",
            data={"operation": "generate", "input_ref": recorder.blob(identifier)},
        )
        if identifier == "a":
            episode.event(
                "llm",
                "call.failed",
                operation_id="same-id",
                data={"operation": "generate", "error_type": "TimeoutError"},
            )
        episode.event("llm", "sdk.event", data={"session_id": identifier, "method": "status"})
    result = project(recorder, "interrupted")
    assert len(result["items"]) == 2
    assert [v["interaction"]["status"] for v in result["items"]] == [
        "Failed",
        "No response recorded",
    ]
    assert [v["interaction"]["input"] for v in result["items"]] == ["a", "b"]


def test_window_partial_append_and_rotation_refresh_cursor(tmp_path):
    recorder = ExperimentRecorder(tmp_path / "run")
    recorder.manifest["recording"].pop("storage")
    (recorder.root / "manifest.json").write_text(json.dumps(recorder.manifest))
    episode = recorder.episode()
    store = LiveExperiments(recorder.root)
    episode.event("llm", "request.submitted", data={"body": "hello"})
    first = llm_window(store, ".")
    assert len(first["events"]) == 1
    assert llm_window(store, ".", cursor=first["cursor"])["unchanged"]
    path = episode.directory / "llm.jsonl"
    raw = path.read_bytes()
    row = json.loads(raw)
    row["sequence"] = 2
    row["event_id"] = "second"
    line = json.dumps(row).encode()
    path.write_bytes(raw + line[:-3])
    partial = llm_window(store, ".", cursor=first["cursor"])
    assert len(partial["events"]) == 1
    path.write_bytes(raw + line + b"\n")
    assert len(llm_window(store, ".", cursor=partial["cursor"])["events"]) == 2
    path.rename(path.with_suffix(".old"))
    path.write_bytes(raw)
    assert len(llm_window(store, ".", cursor=partial["cursor"])["events"]) == 1


def test_shell_session_is_visible_without_fabricating_training_turns(tmp_path):
    from robouse_rsi.config.hexashell import HexaShellConfig
    from robouse_rsi.integrations.providers.codex_shell import CodexShellSession
    from robouse_rsi.runtime.datasets.dialogues import dialogue

    recorder = ExperimentRecorder(tmp_path / "run", {"recording": {"primary": "logs"}})
    episode = recorder.episode()
    session = CodexShellSession(HexaShellConfig(), tmp_path, tmp_path)
    with episode.scope():
        session.record(
            "shell.session.started",
            prompt="Use robo to fold",
            model="test-model",
            training_eligible=False,
        )
    before = project(recorder)
    assert len(before["items"]) == 1
    with episode.scope():
        session.record(
            "shell.session.completed",
            events=[{"type": "turn.completed"}],
            returncode=0,
            accounting={"reported_usage": {"input_tokens": 20, "output_tokens": 4}},
            training_eligible=False,
        )
    after = project(recorder)
    assert len(after["items"]) == 1
    item = after["items"][0]["interaction"]
    assert item["native"] and item["usage"] is None
    assert item["title"] == "Shell model session (public records)"
    assert "not a per-request training sample" in item["note"]
    assert after["sessions"][0]["usage"]["input_tokens"] == 20
    assert dialogue(events(recorder.root, category="llm"), {}) is None
    episode.finish("completed")
    recorder.finish("completed")
    recorder.close()
