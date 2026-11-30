"""Combined model-context and cell evidence views over real recorded events."""

import json

import numpy as np
from test_ui_browser import browser as browser


def test_cell_links_recorded_model_turn_and_execution_feedback(browser):
    client, episode = browser
    code = "robo.move()\nunknown"
    episode.event(
        "llm",
        "call.started",
        operation_id="model-45",
        data={
            "operation": "generate",
            "turn": 45,
            "input_ref": {"prompt": "Move once"},
        },
    )
    episode.event(
        "llm",
        "call.completed",
        operation_id="model-45",
        data={
            "operation": "generate",
            "output_ref": {
                "output": [
                    {
                        "type": "function_call",
                        "call_id": "python-45",
                        "name": "python",
                        "arguments": '{"code":"robo.move()\\nunknown"}',
                    }
                ]
            },
        },
    )
    episode.event(
        "runtime",
        "call.started",
        operation_id="execution-45",
        data={
            "operation": "python",
            "tool_call_id": "python-45",
        },
    )
    episode.event(
        "benchmark",
        "robot.transition",
        data={
            "observation": {"step": 0, "images": {"head": np.zeros((8, 8, 3), dtype=np.uint8)}},
            "next_observation": {
                "step": 1,
                "images": {"head": np.full((8, 8, 3), 255, dtype=np.uint8)},
            },
        },
    )
    episode.event(
        "runtime",
        "code_policy.primitives",
        data={
            "cell": 1,
            "step_before": 0,
            "step_after": 1,
            "calls": [{"tool": "move", "kwargs": {}, "ok": True}],
        },
    )
    episode.event(
        "runtime",
        "tool_results",
        data={
            "record": {
                "tool": "python",
                "call_id": "python-45",
                "input": {"code": code},
                "output": {"cell": 1, "stdout": "", "exception": "NameError: unknown"},
                "returned_images": [],
            }
        },
    )
    client.wait("!$('cells').hidden && $('cell-meta').textContent.includes('Call 45')")
    # The simplified activity view must still ingest the events used by cells and cameras.
    assert client.evaluate(
        "document.querySelectorAll('#panels > .panel').length === 2 && "
        "!$('benchmark-events') && !$('runtime-events')"
    )
    assert client.evaluate(
        "state.events.benchmark.length > 0 && state.events.runtime.length > 0 && "
        "document.querySelectorAll('#scene-images img').length > 0"
    )
    assert client.evaluate("$('cell-code').textContent") == code
    assert client.evaluate("$('cell-status').textContent") == "Code error"
    assert "1 control step executed" in client.evaluate("$('cell-meta').textContent")
    assert "Related model interaction 1" not in client.evaluate("$('cell-meta').textContent")
    assert client.evaluate("document.querySelectorAll('#cell-call-body li').length") == 1
    assert "0 images" in client.evaluate("$('cell-image-note').textContent")
    client.evaluate(
        "[...$('cell-actions').children].find(b=>b.textContent==='Before execution').click()"
    )
    assert client.evaluate("$('scene-step').textContent") == "Step 0"
    client.evaluate(
        "[...$('cell-actions').children].find(b=>b.textContent==='After execution').click()"
    )
    assert client.evaluate("$('scene-step').textContent") == "Step 1"
    client.evaluate(
        "[...$('cell-actions').children].find(b=>b.textContent==='View model interaction').click()"
    )
    assert "Call 45" in client.evaluate("$('detail-title').textContent")
    assert "NameError: unknown" in client.evaluate("$('detail-body').textContent")
    progress = episode.directory / "programs/session-state.json"
    progress.parent.mkdir(parents=True, exist_ok=True)
    progress.write_text(
        json.dumps(
            {
                "budget": {
                    "executions_used": 1,
                    "executions_remaining": 9,
                    "native_steps_remaining": 19,
                    "total_executed_steps": 1,
                    "resets": 0,
                    "elapsed_seconds": 2.0,
                    "seconds_remaining": 598.0,
                    "reset_available": False,
                }
            }
        )
    )
    client.wait(
        "!$('method-state').hidden && $('method-state').textContent.includes('1 executions used')"
    )
    assert client.evaluate(
        "!$('cells').hidden && $('cell-code').textContent.includes('robo.move()')"
    )
    assert client.evaluate(
        "(() => {resetStream(); return $('cells').hidden && $('method-state').hidden;})()"
    )
    client.wait("!$('cells').hidden && !$('method-state').hidden")
    assert "Call 45" in client.evaluate("$('cell-meta').textContent")


def test_cell_video_window_uses_recorded_frames_and_rejects_missing_mapping(browser):
    client, _ = browser
    result = client.evaluate(
        "cellMediaWindow({fps:25, frames:["
        "{frame:0,control_step:20},{frame:1,control_step:21}]},20,21)"
    )
    assert result == {"start": 0, "end": 0.08}
    assert client.evaluate("cellMediaWindow({fps:25,frames:[]},20,21)") is None
    assert client.evaluate("cellMediaWindow({fps:0,frames:[]},20,21)") is None
