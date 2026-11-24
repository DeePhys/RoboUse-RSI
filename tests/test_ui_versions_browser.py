"""Versioned workspaces read actual recordings without changing the original UI."""

import hashlib
import json

import numpy as np
from test_ui_browser import browser as browser
from test_ui_versions_server import campaign as campaign


def navigate(client, path):
    client.evaluate(f"location.href={json.dumps(client.dashboard_server.url + path)}")
    client.wait("document.readyState === 'complete'")


def test_ui2_recorded_cell_observations_search_and_pause(browser):
    client, episode = browser
    episode.event(
        "llm",
        "call.started",
        operation_id="model-45",
        role="coder",
        data={"operation": "generate", "turn": 45, "input_ref": {"prompt": "Move once"}},
    )
    episode.event(
        "llm",
        "call.completed",
        operation_id="model-45",
        role="coder",
        data={"operation": "generate", "output_ref": {"text": "Inspect before moving"}},
    )
    episode.event(
        "runtime",
        "call.started",
        operation_id="execute-45",
        data={"operation": "python", "tool_call_id": "python-45"},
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
                "input": {"code": "robo.move()\nunknown"},
                "output": {"cell": 1, "stdout": "", "exception": "NameError: unknown"},
                "returned_images": [],
            }
        },
    )
    navigate(client, "/ui2/?run=run")
    client.wait("document.querySelector('#activity-panel').innerText.includes('Call 45')")
    client.wait("document.querySelector('#cameras img')?.naturalWidth > 0")
    assert client.evaluate("document.querySelector('#task-outcome').textContent") == "Not evaluated"
    methods = client.evaluate("document.querySelector('#method-filters').innerText")
    assert all(
        name in methods
        for name in (
            "RoboProbe",
            "RoboICL",
            "PyRUA-Lean",
            "HexaShell",
            "HarnessVLA",
            "EMERGE-Policy",
            "Spotter",
            "EmbodiedEVO",
        )
    )
    client.evaluate("document.querySelector('#tab-execution').click()")
    client.wait("document.querySelector('#activity-panel').innerText.includes('Python cell 1')")
    client.evaluate(
        "[...document.querySelectorAll('.activity-row')].find(row=>row.innerText.includes('Python cell 1')).click()"
    )
    client.wait("document.querySelector('#inspector-content').innerText.includes('robo.move()')")
    assert "Code error" in client.evaluate("document.querySelector('#inspector-content').innerText")
    client.evaluate(
        "document.querySelector('#activity-search').value='no-match-28157'; document.querySelector('#activity-search').dispatchEvent(new Event('input'))"
    )
    client.wait("!document.querySelector('#activity-panel .activity-row')")
    client.evaluate(
        "document.querySelector('#activity-search').value=''; document.querySelector('#activity-search').dispatchEvent(new Event('input'))"
    )
    client.evaluate("document.querySelector('#pause-updates').click()")
    assert "Resume" in client.evaluate(
        "document.querySelector('#pause-updates').getAttribute('aria-label')"
    )
    client.evaluate("document.querySelector('#pause-updates').click()")
    assert "Pause" in client.evaluate(
        "document.querySelector('#pause-updates').getAttribute('aria-label')"
    )
    assert client.evaluate("document.documentElement.lang") == "en"
    assert client.evaluate("document.documentElement.scrollWidth <= innerWidth")
    attachment = episode.experiment.root / "artifacts/preview.txt"
    attachment.parent.mkdir(exist_ok=True)
    attachment.write_text("Recorded tool output for preview")
    ref = {
        "artifact_ref": "artifacts/preview.txt",
        "encoding": "text",
        "sha256": hashlib.sha256(attachment.read_bytes()).hexdigest(),
    }
    client.evaluate(
        f"(async()=>{{const {{renderContent}}=await import('/ui-shared/data.js'); const box=renderContent({json.dumps(ref)},'run');box.id='preview-test';document.body.append(box);box.querySelector('button').click();}})()"
    )
    client.wait(
        "document.querySelector('#preview-test').innerText.includes('Recorded tool output for preview')"
    )
    ref["sha256"] = "0" * 64
    client.evaluate(
        f"(async()=>{{const {{renderContent}}=await import('/ui-shared/data.js'); const box=renderContent({json.dumps(ref)},'run');box.id='bad-preview-test';document.body.append(box);box.querySelector('button').click();}})()"
    )
    client.wait(
        "document.querySelector('#bad-preview-test').innerText.includes('checksum mismatch')"
    )
    assert "Recorded tool output" not in client.evaluate(
        "document.querySelector('#bad-preview-test').innerText"
    )


def test_ui3_campaign_trials_knowledge_and_recorded_evaluation(browser, campaign):
    client, _ = browser
    navigate(client, "/ui3/?campaign=transfer-study")
    client.wait("document.querySelector('#title').innerText === 'real-transfer-study'")
    client.wait("document.querySelectorAll('#trial-rows tr').length === 2")
    assert "Playground" in client.evaluate("document.querySelector('#phases').innerText")
    assert "Test" in client.evaluate("document.querySelector('#phases').innerText")
    client.evaluate("document.querySelector('#tab-knowledge').click()")
    client.wait("!document.querySelector('#view-knowledge').hidden")
    assert "shared" in client.evaluate("document.querySelector('#knowledge-view').innerText")
    client.evaluate("document.querySelector('#knowledge-view .snapshot-select').click()")
    client.wait(
        "document.querySelector('#inspector-body').innerText.includes('Use the observed box opening')"
    )
    assert "Verified" in client.evaluate("document.querySelector('#inspector-body').innerText")
    client.evaluate("document.querySelector('#tab-evaluation').click()")
    client.wait("!document.querySelector('#view-evaluation').hidden")
    text = client.evaluate("document.querySelector('#evaluation-view').innerText")
    assert "100%" in text or "100.0%" in text
    assert "do not establish a knowledge improvement" in text.lower()
    client.evaluate(
        "document.querySelector('#tab-trials').click(); document.querySelector('#trial-search').value='no-match-28157'; document.querySelector('#trial-search').dispatchEvent(new Event('input'))"
    )
    client.wait("document.querySelectorAll('#trial-rows tr').length === 0")
    assert not client.evaluate("document.querySelector('#trial-empty').hidden")
    assert client.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_ui3_independent_records_do_not_imply_a_frozen_research_pipeline(browser):
    client, _ = browser
    navigate(client, "/ui3/")
    client.wait("document.querySelector('#trial-rows tr') !== null")
    text = client.evaluate("document.querySelector('#phases').innerText")
    assert "frozen" not in text.lower() or "no frozen" in text.lower()
    assert "Run record" in client.evaluate("document.querySelector('#trial-rows').innerText")
    assert "No campaign" in client.evaluate("document.querySelector('#notice').innerText")
    client.evaluate("document.querySelector('#tab-evaluation').click()")
    assert "0 / 0 scored" in client.evaluate("document.querySelector('#evaluation-view').innerText")
