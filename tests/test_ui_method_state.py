"""The browser shows stored plan states and distinct code-session budgets."""

import json
from types import SimpleNamespace

from test_ui_browser import browser  # noqa: F401 -- shared real Chromium fixture


def test_launcher_mode_keeps_directory_marker_and_list_refresh(browser):  # noqa: F811
    client, _ = browser
    client.dashboard_server.launcher = SimpleNamespace(
        view=lambda: {
            "experiments": [{"id": "probe", "label": "Probe", "timeout_seconds": 5}],
            "job": None,
        }
    )
    client.wait("!document.querySelector('#experiment-launch').hidden")
    assert client.evaluate("!!document.getElementById('root')")
    assert "enabled" in client.evaluate("document.getElementById('interface-mode').textContent")
    client.evaluate("refreshRuns()")
    client.wait("!state.listError && state.runs.length > 0")
    assert client.evaluate("document.getElementById('root').textContent.length > 0")


def test_plan_and_budget_projection_is_literal_and_updates(browser):  # noqa: F811 -- pytest fixture
    client, episode = browser
    state = episode.directory / "method-state/emerge/view.json"
    state.parent.mkdir(parents=True)
    value = {
        "mode": "execution",
        "revision": 2,
        "steps": [
            {
                "status": "completed",
                "target_change": "first",
                "objects": ["fixture"],
                "criteria": ["observed"],
                "evidence": "verified",
            },
            {
                "status": "active",
                "target_change": "<img src=x onerror=alert(1)>",
                "objects": ["fixture"],
                "criteria": ["goal unmet"],
            },
        ],
        "recovery_stack": [{"target_change": "repair", "parent": "step-2"}],
    }
    state.write_text(json.dumps(value))
    client.wait(
        "document.querySelector('#method-state').textContent.includes('Recovery stack · 1')"
    )
    assert client.evaluate("document.querySelectorAll('#method-state img').length") == 0
    assert "Verified complete · first" in client.evaluate(
        "document.querySelector('#method-state').textContent"
    )
    value["steps"][1]["status"] = "completed"
    value["recovery_stack"] = []
    state.write_text(json.dumps(value))
    client.wait(
        "document.querySelector('#method-state').textContent.includes('Recovery stack · 0')"
    )
    path = episode.directory / "programs/session-state.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "budget": {
                    "executions_used": 2,
                    "executions_remaining": 1,
                    "native_steps_remaining": 4,
                    "total_executed_steps": 7,
                    "resets": 1,
                    "elapsed_seconds": 20.0,
                    "seconds_remaining": 40.0,
                    "reset_available": True,
                }
            }
        )
    )
    client.wait("document.querySelector('#method-state').textContent.includes('7 total steps')")
    text = client.evaluate("document.querySelector('#method-state').textContent")
    assert "2 executions used · 1 remaining" in text
    assert "4 scene steps left" in text and "40.0s exploration time remaining" in text
