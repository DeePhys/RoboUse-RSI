import json
import multiprocessing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.recording.format import pack_interaction, unpack_interaction
from robouse_rsi.evaluation.records.experiments import events
from robouse_rsi.evaluation.records.live import LiveExperiments, llm_window
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.ui.views.conversations import conversations
from robouse_rsi.ui.views.presentation import EventPresentation


def documents(episode, category="llm"):
    return sorted((episode.directory / category).glob("*.json"))


@pytest.mark.parametrize("mode", ["standard", "replay", "debug"])
def test_one_authoritative_file_exact_strings_and_no_reading_copies(tmp_path, mode):
    run = ExperimentRecorder(tmp_path / mode, mode=mode)
    episode = run.episode()
    prompt = '{ "nested": "' + "真实输入 " * 100 + '", "x": 2 }\n'
    request = {"messages": [{"role": "user", "content": prompt}], "api_key": "secret"}
    answer = {"tool": "act", "arguments": '{ "actions": [[1,2]] }'}

    def invoke():
        record_evidence("llm", "request.submitted", body=request)
        record_evidence("llm", "response.received", body=answer, usage={"input_tokens": 17})
        return answer

    episode.call("llm", "generate", invoke, request, role="planner")
    files = documents(episode)
    assert len(files) == 1
    raw = files[0].read_text()
    doc = json.loads(raw)
    assert doc["status"] == "completed"
    assert doc["input"]["messages"][0]["content"] == prompt
    assert doc["output"] == answer
    assert doc["usage"] == {"input_tokens": 17}
    assert raw.count("真实输入") == 100  # request body and adapter input share one payload
    assert raw.count("[[1,2]]") == 1  # provider response and return value also share one
    assert "secret" not in raw
    assert raw == json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    assert not list(episode.directory.glob("*.jsonl"))
    assert not list(episode.directory.glob("*.formatted.json"))
    assert not (episode.directory / "dialogues").exists()
    assert not (run.root / "artifacts/json").exists()
    assert not (run.root / "artifacts/text").exists()
    rows = events(run.root, category="llm", resolve=True)
    assert rows[0]["data"]["input_ref"]["messages"][0]["content"] == prompt
    assert rows[1]["data"]["body"] == rows[0]["data"]["input_ref"]
    assert rows[-1]["data"]["output_ref"] == answer
    assert unpack_interaction(pack_interaction(rows)) == rows


def test_atomic_failure_keeps_previous_input_and_retry_recovers(tmp_path, monkeypatch):
    import robouse_rsi.runtime.recording as module

    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    episode.event("llm", "call.started", operation_id="a", data={"input_ref": {"task": "pick"}})
    path = documents(episode)[0]
    before = path.read_bytes()
    original = Path.replace

    def fail(source, target):
        if Path(target) == path:
            raise OSError("replacement interrupted")
        return original(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail)
        with pytest.raises(OSError):
            episode.event("llm", "call.completed", operation_id="a", data={"output_ref": "done"})
    assert path.read_bytes() == before
    assert not list(path.parent.glob("*.tmp"))
    attached = module.ExperimentRecorder(run.root, attach=True).episode()
    attached.event("llm", "call.completed", operation_id="a", data={"output_ref": "done"})
    assert len(documents(episode)) == 1
    assert json.loads(path.read_text())["output"] == "done"


def test_live_update_pagination_and_no_duplicate_events(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    store = LiveExperiments(run.root)
    initial = store.snapshot(".")
    episode.event("llm", "call.started", operation_id="a", data={"input_ref": "hello"})
    pending = store.snapshot(".", cursor=initial["cursor"])
    window = llm_window(store, ".")
    assert len(window["events"]) == 1
    assert llm_window(store, ".", cursor=window["cursor"])["unchanged"]
    episode.event("llm", "call.completed", operation_id="a", data={"output_ref": "hi"})
    complete = store.snapshot(".", cursor=pending["cursor"])
    assert [r["event"] for r in complete["events"]] == ["call.completed"]
    assert not store.snapshot(".", cursor=complete["cursor"])["events"]
    updated = llm_window(store, ".", cursor=window["cursor"])
    assert len(updated["events"]) == 2
    assert (
        conversations(updated["events"], EventPresentation(run.root))["items"][0]["interaction"][
            "output"
        ]
        == "hi"
    )
    for i in range(9):
        episode.event("policy", "tick", data={"i": i})
    seen, cursor = [], None
    for _ in range(20):
        page = store.snapshot(".", cursor=cursor, limit=2)
        assert len(page["events"]) <= 2
        seen.extend(page["events"])
        cursor = page["cursor"]
        if not page["more"]:
            break
    assert len(seen) == len({r["event_id"] for r in seen}) == 12
    assert seen == events(run.root)


@pytest.mark.parametrize("location", ["file", "category", "diagnostics"])
def test_live_readers_reject_interaction_links_outside_run(tmp_path, location):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    episode.call("llm", "generate", lambda: "saved", "request", role="planner")
    path = documents(episode)[0]
    store = LiveExperiments(run.root)
    # Warm the file reader before replacing a path with a link.
    store.snapshot(".")
    llm_window(store, ".")
    if location == "file":
        outside = tmp_path / "outside.json"
        path.rename(outside)
        path.symlink_to(outside)
    elif location == "category":
        parent = path.parent
        outside = tmp_path / "outside-category"
        parent.rename(outside)
        parent.symlink_to(outside, target_is_directory=True)
    else:
        outside = tmp_path / "outside-diagnostics"
        outside.mkdir()
        path.rename(outside / ("llm-" + path.name))
        (episode.directory / "diagnostics").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="leaves"):
        store.snapshot(".")
    with pytest.raises(ValueError, match="leaves"):
        llm_window(store, ".")


def test_live_readers_report_in_run_interaction_file_links_without_reading_them(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    episode.call("llm", "generate", lambda: "saved", "request", role="planner")
    path = documents(episode)[0]
    target = run.root / "saved-interaction.json"
    path.rename(target)
    path.symlink_to(target)
    store = LiveExperiments(run.root)
    snapshot = store.snapshot(".")
    assert not any(row["category"] == "llm" for row in snapshot["events"])
    assert any("symbolic links" in error["error"] for error in snapshot["errors"])
    window = llm_window(store, ".")
    assert window["events"] == []
    assert any("symbolic links" in error for error in window["errors"])


def _worker(root, role):
    recorder = ExperimentRecorder(root, attach=True).episode()
    for index in range(4):
        recorder.call(
            "llm", "generate", lambda: {"role": role}, {"index": index, "role": role}, role=role
        )


def test_process_writes_and_live_reads_preserve_causal_pairs(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    context = multiprocessing.get_context("spawn")
    processes = [
        context.Process(target=_worker, args=(str(run.root), role))
        for role in ["planner", "screen"]
    ]
    for process in processes:
        process.start()
    store = LiveExperiments(run.root)
    seen, cursor = [], None
    while any(p.is_alive() for p in processes):
        page = store.snapshot(".", cursor=cursor, limit=3)
        seen.extend(page["events"])
        cursor = page["cursor"]
    for process in processes:
        process.join(10)
        assert process.exitcode == 0
    while True:
        page = store.snapshot(".", cursor=cursor, limit=3)
        seen.extend(page["events"])
        cursor = page["cursor"]
        if not page["more"]:
            break
    assert seen == events(run.root)
    assert len(seen) == 17
    assert len(documents(episode)) == 8
    for path in documents(episode):
        item = json.loads(path.read_text())
        assert item["input"]["role"] == item["output"]["role"] == item["role"]


def test_unrelated_files_not_rewritten_and_binary_evidence_moves(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    array = np.arange(60, dtype=np.uint8).reshape(4, 5, 3)
    episode.call("llm", "generate", lambda: "done", {"image": array})
    path = documents(episode)[0]
    before = path.stat().st_mtime_ns
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda i: episode.event("runtime", "tick", data={"i": i}), range(9)))
    assert path.stat().st_mtime_ns == before
    target = tmp_path / "moved"
    run.root.rename(target)
    incoming = events(target, category="llm", resolve=True)[0]["data"]["input_ref"]
    np.testing.assert_array_equal(incoming["image"], array)


def test_multiple_public_submissions_and_tool_feedback_are_lossless(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    for number in [1, 2]:
        episode.event(
            "llm", "request.submitted", operation_id="retry", data={"prompt": f"attempt {number}"}
        )
    episode.event(
        "llm",
        "call.completed",
        operation_id="retry",
        data={
            "output_ref": {
                "output": [
                    {"type": "function_call", "name": "act", "call_id": "tool-1", "arguments": "{}"}
                ]
            }
        },
    )
    episode.event(
        "runtime", "tool_results", data={"record": {"call_id": "tool-1", "executed_steps": 10}}
    )
    rows = events(run.root, category="llm")
    assert [r["data"]["prompt"] for r in rows[:2]] == ["attempt 1", "attempt 2"]
    window = llm_window(LiveExperiments(run.root), ".")
    grouped = conversations(window["events"], EventPresentation(run.root))
    assert grouped["items"][0]["interaction"]["feedback"][0]["result"]["executed_steps"] == 10


def test_original_legacy_journals_still_read_and_no_new_mirrors(tmp_path):
    run = ExperimentRecorder(tmp_path / "legacy")
    run.manifest["recording"].pop("storage")
    (run.root / "manifest.json").write_text(json.dumps(run.manifest))
    episode = run.episode()
    episode.call("llm", "generate", lambda: "done", "task")
    assert (episode.directory / "llm.jsonl").exists()
    assert not list(episode.directory.glob("*.formatted.json"))
    assert events(run.root) == LiveExperiments(run.root).snapshot(".")["events"]
    assert len(llm_window(LiveExperiments(run.root), ".")["events"]) == 2


def test_interrupted_call_file_preserves_input_and_unknown_output(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    episode.event("llm", "call.started", operation_id="pending", data={"input_ref": "pick"})
    before = events(run.root, category="llm")
    episode.finish("interrupted")
    saved = json.loads(documents(episode)[0].read_text())
    assert saved["status"] == "interrupted" and saved["input"] == "pick"
    assert "output" not in saved
    assert events(run.root, category="llm") == before
    assert json.loads((episode.directory / "result.json").read_text())["task"]["success"] is None


def test_unknown_layout_is_not_silently_read_as_empty_legacy_logs(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    run.episode()
    run.manifest["recording"]["storage"] = "future-format"
    (run.root / "manifest.json").write_text(json.dumps(run.manifest))
    with pytest.raises(ValueError, match="storage"):
        events(run.root)
    with pytest.raises(ValueError, match="storage"):
        LiveExperiments(run.root).snapshot(".")
    with pytest.raises(ValueError, match="storage"):
        ExperimentRecorder(run.root, attach=True)


def test_llm_message_field_names_are_clear_and_restore_exact_protocol(tmp_path):
    run = ExperimentRecorder(tmp_path / "run")
    episode = run.episode()
    incoming = {
        "instructions": "control the robot",
        "input": [
            {"role": "user", "content": "pick"},
            {
                "type": "function_call_output",
                "call_id": "previous",
                "output": '{"input": "literal user field"}',
            },
        ],
    }
    outgoing = {
        "id": "response-1",
        "output": [{"type": "function_call", "name": "act", "arguments": '{"input": [1,2]}'}],
        "status": "completed",
    }

    def invoke():
        record_evidence("llm", "request.submitted", body=incoming)
        record_evidence("llm", "response.received", body=outgoing)
        return outgoing

    episode.call("llm", "generate", invoke, incoming)
    path = documents(episode)[0]
    saved = json.loads(path.read_text())
    assert "input" not in saved["input"] and saved["input"]["messages"] == incoming["input"]
    assert "output" not in saved["output"] and saved["output"]["items"] == outgoing["output"]
    assert path.read_text().count("literal user field") == 1
    rows = events(run.root, category="llm")
    assert rows[0]["data"]["input_ref"] == rows[1]["data"]["body"] == incoming
    assert rows[-1]["data"]["output_ref"] == rows[-2]["data"]["body"] == outgoing
    assert unpack_interaction(pack_interaction(rows)) == rows
    projected = conversations(rows, EventPresentation(run.root))
    assert projected["items"][0]["interaction"]["input"] == incoming
    assert projected["items"][0]["interaction"]["output"] == outgoing


def test_field_aliases_do_not_rename_tool_arguments_or_colliding_keys():
    for value in ({"input": {"temperature": 1}}, {"input": [], "messages": ["existing"]}):
        rows = [{"category": "llm", "event": "request.submitted", "data": {"body": value}}]
        document = pack_interaction(rows)
        assert document["input"] == value
        assert "field_aliases" not in document
        assert unpack_interaction(document) == rows


@pytest.mark.parametrize(
    ("payload", "alias"),
    [({"messages": [], "input": [1]}, "input"), ({"messages": []}, "instructions")],
)
def test_unpack_rejects_invalid_conversation_aliases(payload, alias):
    rows = [{"category": "llm", "event": "request.submitted", "data": {"body": payload}}]
    document = pack_interaction(rows)
    document["field_aliases"] = {"input": {"messages": alias}}
    with pytest.raises(ValueError, match="Invalid conversation field aliases"):
        unpack_interaction(document)
