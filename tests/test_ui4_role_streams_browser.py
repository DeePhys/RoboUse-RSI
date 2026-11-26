"""Recorded module I/O remains paired, live, inspectable, and correctly filtered."""

import json

from test_ui4_browser import navigate, set_method
from test_ui_browser import browser as browser


def record_call(episode, category, operation, identifier, payload, output, role):
    episode.event(
        category,
        "call.started",
        operation_id=identifier,
        role=role,
        data={"operation": operation, "input_ref": payload},
    )
    episode.event(
        category,
        "call.completed",
        operation_id=identifier,
        role=role,
        data={"operation": operation, "output_ref": output, "duration_ms": 25},
    )


def test_ui4_roboicl_context_window_and_reference_records_are_readable(browser):
    client, episode = browser
    set_method(episode, "RoboICL")
    records = {
        "context_window": {"turn": 26, "retained_chunks": 7, "omitted_chunks": 18},
        "image_budget": {"train_images": 24, "image_limit": 50},
        "head_calibration_context": {"camera_source": "Saved live camera calibration"},
        "train_reference_checks": {"passed": True, "source_sha256": "saved-demo-checksum"},
    }
    for name, value in records.items():
        episode.event(
            "runtime",
            name,
            operation_id="request_000026",
            data={"source": name + ".jsonl", "record": value},
        )
    navigate(client, "/ui4/?run=run")
    client.wait("document.querySelectorAll('#context-stream-events .role-call').length === 4")
    context = client.evaluate("document.querySelector('#context-stream-events').innerText")
    assert "Record model context window · Call 26" in context
    assert "retained chunks: 7" in context and "omitted chunks: 18" in context
    assert "train images: 24" in context
    assert "No interactions recorded" not in context
    client.evaluate("document.querySelector('#context-stream-events .role-call').click()")
    client.wait("document.querySelector('#function-dialog').open")
    detail = client.evaluate("document.querySelector('#function-body').innerText")
    assert "Runtime record" in detail
    assert "Input was not saved" in detail
    assert "retained_chunks\n7" in detail
    assert "omitted_chunks\n18" in detail
    client.evaluate(
        "document.querySelector('#function-close').click(); document.querySelector('.function-card[data-role=context] .function-open').click()"
    )
    client.wait(
        "document.querySelector('#function-body .function-evidence-list button:not(:disabled)') !== null"
    )
    assert "context_window" in client.evaluate("document.querySelector('#function-body').innerText")


def test_ui4_pairs_recorded_context_execution_and_learning_inputs_outputs(browser):
    client, episode = browser
    set_method(episode, "EmbodiedEVO")
    record_call(
        episode,
        "runtime",
        "memory.read",
        "memory-null",
        {"query": "previous grasp demonstration"},
        None,
        "memory",
    )
    record_call(
        episode,
        "benchmark",
        "execute",
        "benchmark-action",
        {"action": [0.125, 0.25], "steps": 1},
        {"executed_steps": 1, "receipt": "benchmark receipt"},
        "executor",
    )
    record_call(
        episode,
        "runtime",
        "intervention.execute",
        "runtime-intervention",
        {"plan": "Clear the gripper before recovery"},
        {"status": "applied", "step": 9},
        "executor",
    )
    record_call(
        episode,
        "runtime",
        "python.execute",
        "python-control",
        {"code": "print('paired Python evidence')"},
        {"stdout": "paired Python evidence", "value": 7},
        "executor",
    )
    record_call(
        episode,
        "runtime",
        "knowledge.write",
        "publish-lesson",
        {"path": "skills/stack.md", "content": "Grasp before stacking"},
        {"revision": "rev-2", "stored": True},
        "learner",
    )
    navigate(client, "/ui4/?run=run")
    client.wait(
        "document.querySelectorAll('#context-stream-events .role-call').length === 1 && "
        "document.querySelectorAll('#execution-stream-events .role-call').length === 3 && "
        "document.querySelectorAll('#learning-stream-events .role-call').length === 1"
    )
    assert client.evaluate(
        "[...document.querySelectorAll('#functional-roles .role-call')].every(row => "
        "JSON.stringify([...row.querySelectorAll('.role-io-label')].map(x => x.textContent)) "
        "=== JSON.stringify(['Input', 'Output']))"
    )
    context = client.evaluate("document.querySelector('#context-stream-events').innerText")
    assert "previous grasp demonstration" in context
    assert "Empty result (null)" in context
    assert "Returned" in context
    client.evaluate("document.querySelector('#context-stream-events .role-call').click()")
    client.wait("document.querySelector('#function-dialog').open")
    assert client.evaluate("document.querySelector('#function-subtitle').textContent") == (
        "Context · Input / Output"
    )
    assert "previous grasp demonstration" in client.evaluate(
        "document.querySelector('#function-body').innerText"
    )
    assert (
        client.evaluate(
            "[...document.querySelectorAll('#function-body .policy-content')].find(section => "
            "section.querySelector('h3').textContent === 'Output').innerText"
        ).split()
        == "Output No data provided for this call.".split()
    )
    assert "No payload is inferred" not in client.evaluate(
        "document.querySelector('#function-body').innerText"
    )
    client.evaluate("document.querySelector('#function-close').click()")
    execution = client.evaluate("document.querySelector('#execution-stream-events').innerText")
    assert "benchmark receipt" in execution and "Benchmark call" in execution
    assert "Clear the gripper before recovery" in execution and "applied" in execution
    assert "paired Python evidence" in execution
    client.evaluate(
        "[...document.querySelectorAll('#execution-stream-events .role-call')].find(row => "
        "row.textContent.includes('paired Python evidence')).click()"
    )
    client.wait("document.querySelector('#function-dialog').open")
    assert "print('paired Python evidence')" in client.evaluate(
        "document.querySelector('#function-body').innerText"
    )
    assert "paired Python evidence" in client.evaluate(
        "[...document.querySelectorAll('#function-body .policy-content')].find(section => "
        "section.querySelector('h3').textContent === 'Output').innerText"
    )
    client.evaluate(
        "document.querySelector('#function-close').click(); "
        "document.querySelector('#learning-stream-events .role-call').click()"
    )
    assert client.evaluate("document.querySelector('#function-subtitle').textContent") == (
        "Learning · Input / Output"
    )
    learning = client.evaluate("document.querySelector('#function-body').innerText")
    assert "Grasp before stacking" in learning and "rev-2" in learning
    assert client.evaluate("document.querySelectorAll('#panels > .panel').length") == 2


def test_ui4_live_calls_update_open_details_and_filters_clear_old_episode_io(browser):
    client, episode = browser
    set_method(episode, "EmbodiedEVO")
    episode.event(
        "runtime",
        "call.started",
        operation_id="live-memory",
        role="memory",
        data={"operation": "memory.read", "input_ref": {"query": "live context query"}},
    )
    navigate(client, "/ui4/?run=run")
    client.wait("document.querySelectorAll('#context-stream-events .role-call').length === 1")
    assert "Running" in client.evaluate(
        "document.querySelector('#context-stream-events').innerText"
    )
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#context-stream-events').innerText"
    )
    identifier = client.evaluate(
        "document.querySelector('#context-stream-events .role-call').dataset.callId"
    )
    client.evaluate("document.querySelector('#context-stream-events .role-call').click()")
    client.wait("document.querySelector('#function-dialog').open")
    assert "Awaiting response" in client.evaluate(
        "document.querySelector('#function-body').innerText"
    )
    full_output = "Complete archived context: " + "measured grasp and release evidence; " * 12
    episode.event(
        "runtime",
        "call.completed",
        operation_id="live-memory",
        role="memory",
        data={"operation": "memory.read", "output_ref": {"text": full_output}},
    )
    client.wait(
        "document.querySelector('#function-dialog').open && "
        f"document.querySelector('#function-body').textContent.includes({json.dumps(full_output)})"
    )
    assert (
        client.evaluate("document.querySelectorAll('#context-stream-events .role-call').length")
        == 1
    )
    assert (
        client.evaluate(
            "document.querySelector('#context-stream-events .role-call').dataset.callId"
        )
        == identifier
    )
    assert "Returned" in client.evaluate("document.querySelector('#function-body').innerText")
    episode.event(
        "runtime",
        "call.started",
        operation_id="failed-motion",
        role="executor",
        data={"operation": "python.execute", "input_ref": {"code": "robot.move_to(target)"}},
    )
    episode.event(
        "runtime",
        "call.failed",
        operation_id="failed-motion",
        role="executor",
        data={
            "operation": "python.execute",
            "error_type": "RuntimeError",
            "error": "Robot motion rejected",
        },
    )
    client.wait("document.querySelectorAll('#execution-stream-events .role-call').length === 1")
    failed = client.evaluate("document.querySelector('#execution-stream-events').innerText")
    assert "Failed" in failed and "Error" in failed and "Robot motion rejected" in failed
    client.evaluate(
        "document.querySelector('#function-close').click(); "
        "document.querySelector('#execution-stream-events .role-call').click()"
    )
    client.wait("document.querySelector('#function-dialog').open")
    detail = client.evaluate("document.querySelector('#function-body').innerText")
    assert "Output was not saved" in detail and "Call failed" in detail
    assert "Robot motion rejected" in detail and "RuntimeError" in detail
    assert "Awaiting response" not in detail
    client.evaluate(
        "document.querySelector('#function-close').click(); "
        "document.querySelector('#event-search').value='live context query'; "
        "document.querySelector('#event-search').dispatchEvent(new Event('input'))"
    )
    client.wait(
        "document.querySelectorAll('#context-stream-events .role-call').length === 1 && "
        "document.querySelectorAll('#execution-stream-events .role-call').length === 0"
    )
    client.evaluate(
        "document.querySelector('#event-search').value=''; "
        "document.querySelector('#event-search').dispatchEvent(new Event('input'))"
    )
    client.wait(
        "[...document.querySelector('#role').options].some(option => option.value === 'memory')"
    )
    client.evaluate(
        "document.querySelector('#role').value='memory'; "
        "document.querySelector('#role').dispatchEvent(new Event('change'))"
    )
    client.wait("document.querySelectorAll('#execution-stream-events .role-call').length === 0")
    assert (
        client.evaluate("document.querySelectorAll('#context-stream-events .role-call').length")
        == 1
    )
    client.evaluate("document.querySelector('#clear-filters').click()")
    client.wait("document.querySelectorAll('#execution-stream-events .role-call').length === 1")
    second = episode.experiment.episode("episode_other")
    record_call(
        second,
        "runtime",
        "memory.read",
        "other-memory",
        {"query": "second trajectory context"},
        {"text": "Independent memory for the other trajectory"},
        "memory",
    )
    client.wait("document.querySelectorAll('#context-stream-events .role-call').length === 2")
    client.wait(
        "[...document.querySelector('#episode').options].some(option => option.value === 'episode_other')"
    )
    client.evaluate(
        "document.querySelector('#episode').value='episode_other'; "
        "document.querySelector('#episode').dispatchEvent(new Event('change'))"
    )
    client.wait(
        "document.querySelectorAll('#context-stream-events .role-call').length === 1 && "
        "document.querySelector('#context-stream-events').textContent.includes('second trajectory context')"
    )
    assert "live context query" not in client.evaluate(
        "document.querySelector('#context-stream-events').innerText"
    )
    assert (
        client.evaluate("document.querySelectorAll('#execution-stream-events .role-call').length")
        == 0
    )
    assert not client.evaluate("document.querySelector('#function-dialog').open")
