"""UI 4 keeps the original interaction readers and adds independent role views."""

import json

import numpy as np
from test_ui_browser import browser as browser

from openrsi.runtime.recording import ExperimentRecorder


def navigate(client, path):
    client.evaluate(f"location.href={json.dumps(client.dashboard_server.url + path)}")
    client.wait("document.readyState === 'complete'")
    client.wait("document.querySelectorAll('#functional-roles .function-card').length === 5")


def set_method(episode, method):
    path = episode.experiment.root / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["experiment"]["method"] = method
    path.write_text(json.dumps(manifest))


def test_ui4_preserves_llm_policy_details_and_greys_unused_functions(browser):
    client, episode = browser
    set_method(episode, "Spotter")
    episode.event(
        "llm",
        "call.started",
        operation_id="llm-4",
        role="screen",
        data={
            "operation": "generate",
            "turn": 4,
            "input_ref": {"prompt": "Inspect the current observation"},
        },
    )
    episode.event(
        "llm",
        "call.completed",
        operation_id="llm-4",
        role="screen",
        data={"operation": "generate", "output_ref": {"text": "No intervention required"}},
    )
    episode.event(
        "policy",
        "call.started",
        operation_id="policy-1",
        role="executor",
        data={
            "operation": "predict_actions",
            "input_ref": {
                "instruction": "Move the object",
                "observation": {"images": {"head": np.zeros((8, 8, 3), dtype=np.uint8)}},
            },
        },
    )
    episode.event(
        "policy",
        "call.completed",
        operation_id="policy-1",
        role="executor",
        data={"operation": "predict_actions", "output_ref": {"actions": np.zeros((3, 2))}},
    )
    episode.event("runtime", "screen", role="screen", data={"reason": "Recorded risk check"})
    navigate(client, "/ui4/?run=run")
    client.wait(
        "document.querySelector('.function-card[data-role=learning]').classList.contains('disabled')"
    )
    client.wait(
        "!!document.querySelector('#llm-events .event') && !!document.querySelector('#policy-events .event')"
    )
    assert client.evaluate(
        "[...document.querySelectorAll('#panels > .panel')].map(p=>p.getAttribute('aria-label'))"
    ) == ["LLM logs", "Policy logs"]
    assert (
        client.evaluate("document.querySelectorAll('#functional-roles .role-events').length") == 5
    )
    assert client.evaluate(
        "document.querySelector('.function-card[data-role=learning]').classList.contains('disabled')"
    )
    assert client.evaluate("document.querySelector('#learning-stream-events .role-call') === null")
    assert client.evaluate("document.documentElement.lang") == "en"
    client.evaluate("document.querySelector('#llm-events .event').click()")
    client.wait("document.querySelector('#detail-dialog').open")
    assert "Call 4" in client.evaluate("document.querySelector('#detail-title').textContent")
    assert "No intervention required" in client.evaluate(
        "document.querySelector('#detail-body').innerText"
    )
    client.evaluate(
        "document.querySelector('#detail-dialog').close(); document.querySelector('#policy-events .event').click()"
    )
    client.wait("document.querySelector('#detail-dialog').open")
    assert "Move the object" in client.evaluate("document.querySelector('#detail-body').innerText")
    client.evaluate("document.querySelector('#detail-dialog').close()")
    client.wait(
        "[...document.querySelectorAll('#evaluation-stream-events .role-call')].some(row=>row.textContent.includes('No intervention required'))"
    )
    client.evaluate(
        "[...document.querySelectorAll('#evaluation-stream-events .role-call')].find(row=>row.textContent.includes('No intervention required')).click()"
    )
    client.wait("document.querySelector('#function-dialog').open")
    assert "Input / Output" in client.evaluate(
        "document.querySelector('#function-subtitle').textContent"
    )
    assert "No intervention required" in client.evaluate(
        "document.querySelector('#function-body').textContent"
    )
    client.evaluate(
        "document.querySelector('#function-close').click(); document.querySelector('.function-card[data-role=evaluation] .function-open').click()"
    )
    client.evaluate(
        "document.querySelector('.function-detail-feature[data-feature=detection_verification] .function-detail-action').click()"
    )
    assert "Detection & verification" == client.evaluate(
        "document.querySelector('#function-title').textContent"
    )
    client.wait(
        "document.querySelector('#function-body .function-evidence-list button:not(:disabled)') !== null"
    )
    client.evaluate(
        "document.querySelector('#function-body .function-evidence-list button:not(:disabled)').click()"
    )
    client.wait(
        "document.querySelector('#detail-dialog').open && !document.querySelector('#function-dialog').open"
    )
    assert "Recorded risk check" in client.evaluate(
        "document.querySelector('#detail-body').innerText"
    )


def test_ui4_run_switch_does_not_keep_previous_capabilities(browser):
    client, episode = browser
    set_method(episode, "EmbodiedEVO")
    other = ExperimentRecorder(episode.experiment.root.parent / "other", {"task": "unknown_method"})
    other.episode()
    try:
        navigate(client, "/ui4/?run=run")
        client.wait(
            "document.querySelector('.function-card[data-role=learning]').classList.contains('enabled')"
        )
        client.evaluate("selectRun('other')")
        client.wait(
            "document.querySelector('.function-card[data-role=learning]').classList.contains('unknown') && document.querySelector('#method-badge').textContent !== 'EmbodiedEVO'"
        )
        assert "Not recorded" in client.evaluate(
            "document.querySelector('.function-card[data-role=learning]').innerText"
        )
        assert not client.evaluate("document.querySelector('#function-dialog').open")
    finally:
        other.close()


def test_ui4_retains_code_evidence_under_the_original_readers(browser):
    client, episode = browser
    episode.event(
        "runtime",
        "tool_results",
        data={
            "record": {
                "tool": "python",
                "call_id": "python-1",
                "input": {"code": "print('evidence')"},
                "output": {"cell": 1, "stdout": "evidence", "exception": None},
                "returned_images": [],
            }
        },
    )
    navigate(client, "/ui4/?run=run")
    client.wait("!document.querySelector('#cells').hidden")
    client.evaluate("document.querySelector('#supporting-evidence').open = true")
    assert (
        client.evaluate("document.querySelector('#cell-code').textContent") == "print('evidence')"
    )
    assert "evidence" in client.evaluate("document.querySelector('#cell-output').textContent")
    assert client.evaluate("document.querySelectorAll('#panels > .panel').length") == 2
