"""Browser regressions for complete LLM/tool and policy reading views.

Uses an installed Chromium and websockets; no model or simulator calls.
"""

import json
import shutil
import subprocess
import threading
import time
from urllib.request import urlopen

import numpy as np
import pytest

from openrsi.runtime.recording import ExperimentRecorder
from openrsi.ui.server import DashboardServer


class Browser:
    def __init__(self, socket):
        self.socket, self.sequence = socket, 0

    def evaluate(self, expression):
        self.sequence += 1
        self.socket.send(
            json.dumps(
                {
                    "id": self.sequence,
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": expression,
                        "returnByValue": True,
                        "awaitPromise": True,
                    },
                }
            )
        )
        while True:
            response = json.loads(self.socket.recv(timeout=20))
            if response.get("id") == self.sequence:
                assert "error" not in response, response
                result = response["result"]
                assert "exceptionDetails" not in result, result
                return result["result"].get("value")

    def wait(self, expression):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.evaluate(expression):
                return
            time.sleep(0.1)
        pytest.fail(f"Browser condition timed out: {expression}")


@pytest.fixture
def browser(tmp_path):
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        pytest.skip("Chromium is required for DOM regression tests")
    connect = pytest.importorskip("websockets.sync.client").connect
    recording = ExperimentRecorder(tmp_path / "run", {"task": "ui_browser"})
    episode = recording.episode()
    server = DashboardServer(tmp_path, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = tmp_path / "browser"
    process = subprocess.Popen(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--disable-background-networking",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile}",
            "--remote-debugging-port=0",
            server.url + "/?run=run",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    socket = None
    try:
        deadline = time.monotonic() + 20
        port_file = profile / "DevToolsActivePort"
        while not port_file.exists() and time.monotonic() < deadline:
            assert process.poll() is None
            time.sleep(0.1)
        port = int(port_file.read_text().splitlines()[0])
        with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10) as response:
            page = next(p for p in json.load(response) if p["type"] == "page")
        socket = connect(page["webSocketDebuggerUrl"], max_size=16 * 1024 * 1024)
        client = Browser(socket)
        client.dashboard_server = server
        client.wait("typeof state !== 'undefined' && state.key === 'run' && state.cursor !== ''")
        yield client, episode
    finally:
        if socket:
            socket.close()
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        server.shutdown()
        server.server_close()
        thread.join()
        recording.close()


def test_llm_call_number_survives_window_truncation_and_filtering(browser, monkeypatch):
    client, episode = browser
    monkeypatch.setattr("openrsi.evaluation.records.live.MAX_BATCH_EVENTS", 3)

    def call(turn):
        operation = f"model-{turn}"
        episode.event(
            "llm",
            "call.started",
            operation_id=operation,
            role="planner",
            data={
                "operation": "generate",
                "adapter": "codex_actions",
                "options": {"directory": f"/tmp/episode_000/request-{turn:04d}-fixture"},
                "input_ref": {"prompt": f"request {turn}"},
            },
        )
        episode.event(
            "llm",
            "call.completed",
            operation_id=operation,
            role="planner",
            data={"operation": "generate", "output_ref": {"text": "returned"}},
        )

    call(45)
    client.wait("llmState.items.length === 1 && llmState.items[0].interaction.turn === 45")
    client.evaluate("showDialogue(llmState.items[0])")
    assert client.evaluate("$('detail-title').textContent") == "第 45 次调用 · 模型交互"
    client.evaluate("$('detail-dialog').close()")
    call(46)
    client.wait(
        "llmState.truncated && llmState.items.length === 1 && llmState.items[0].interaction.turn === 46"
    )
    assert "第 46 次调用" in client.evaluate("$('llm-events').textContent")
    assert "当前窗口" in client.evaluate("$('llm-count').textContent")
    assert "首条不一定是第 1 次调用" in client.evaluate("$('llm-usage').textContent")
    client.evaluate("state.search='request 46'; drawDialogues(); showDialogue(llmState.items[0])")
    assert client.evaluate("$('detail-title').textContent") == "第 46 次调用 · 模型交互"
    # Missing recorded turn information must never become a fabricated window ordinal.
    assert (
        client.evaluate("dialogueTitle({interaction:{title:'模型交互',turn:null}})") == "模型交互"
    )


def test_dataset_export_failure_is_visible_without_changing_task_score(browser):
    from openrsi.utils.io.json import atomic_json

    client, episode = browser
    path = episode.experiment.root / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["recording"]["finalization_error"] = "NotImplementedError: unsupported action format"
    manifest["recording"]["media_export"] = {"status": "error", "reason": "encoder unavailable"}
    atomic_json(path, manifest)
    client.wait("!$('recording-status').hidden")
    text = client.evaluate("$('recording-status').textContent")
    assert "原始交互记录已保留" in text and "NotImplementedError" in text
    assert "视频预览生成失败" in text and "encoder unavailable" in text
    assert client.evaluate("$('verdict').textContent") == "尚未评分"
    manifest["recording"].pop("finalization_error")
    manifest["recording"].pop("media_export")
    atomic_json(path, manifest)
    client.wait("$('recording-status').hidden")


@pytest.mark.parametrize(
    "payload,expected",
    [
        (
            {
                "kind": "call",
                "calls": [
                    {
                        "name": "policy.run",
                        "arguments": {
                            "policy": "pi05",
                            "instruction": "Pack the shoe",
                            "max_steps": 50,
                            "id": "target-id",
                        },
                    },
                    {"name": "plan.push", "arguments": {"goal": "Pack the car"}},
                ],
                "note": "Keep the box open",
            },
            [
                "policy.run",
                "Pack the shoe",
                "50",
                "target-id",
                "plan.push",
                "Pack the car",
                "Keep the box open",
            ],
        ),
        (
            {"kind": "call", "name": "pi0_pick", "arguments": {"prompt": "Lift the hammer"}},
            ["pi0_pick", "Lift the hammer"],
        ),
        (
            {
                "role": "assistant",
                "content": "Execute a cell",
                "tool_calls": [
                    {
                        "type": "function",
                        "function": {
                            "name": "python",
                            "arguments": '{"code":"robo.pi0_pick(\\"Pick up the car\\")"}',
                        },
                    }
                ],
            },
            ["Execute a cell", "python", 'robo.pi0_pick("Pick up the car")'],
        ),
        (
            {
                "items": [
                    {"type": "function_call", "name": "move_to", "arguments": '{"arm":"left"}'}
                ]
            },
            ["move_to", "left"],
        ),
        (
            {"type": "tool_use", "name": "python", "input": {"code": "robo.observe()"}},
            ["python", "robo.observe()"],
        ),
        (
            {"verdict": "failed", "reason": "Object remains on the table"},
            ["failed", "Object remains on the table"],
        ),
    ],
)
def test_llm_outputs_show_tools_and_parameters(browser, payload, expected):
    client, _ = browser
    result = client.evaluate(f"renderLLMContent({json.dumps(payload)}, 'run').textContent")
    assert all(text in result for text in expected), result
    assert "本次调用未传入参数" not in result


def test_policy_card_pairs_input_output_and_refreshes_open_dialog(browser):
    client, episode = browser
    request = {
        "instruction": "Put the car inside the box",
        "vision": {
            key: {"color": np.zeros((8, 8, 3), dtype=np.uint8)}
            for key in ("cam_head", "cam_left_wrist", "cam_right_wrist")
        },
        "state": {"joints": np.array([0.2, 0.3], dtype=np.float32)},
    }
    episode.event(
        "policy",
        "call.started",
        operation_id="prediction",
        role="vla",
        data={"operation": "predict_actions", "input_ref": request},
    )
    client.wait("state.events.policy.length === 1")
    client.evaluate("showEvent(state.events.policy[0])")
    client.wait(
        "document.querySelectorAll('#detail-body img').length === 3 && [...document.querySelectorAll('#detail-body img')].every(i=>i.complete && i.naturalWidth>0)"
    )
    assert "Put the car inside the box" in client.evaluate("$('detail-body').textContent")
    assert "策略正在执行" in client.evaluate("$('detail-body').textContent")
    episode.event(
        "policy",
        "call.completed",
        operation_id="prediction",
        role="vla",
        data={
            "operation": "predict_actions",
            "output_ref": [{"left_arm_joint_state": np.array([0.4, 0.5], dtype=np.float32)}] * 12,
        },
    )
    client.wait(
        "$('detail-body').textContent.includes('预测 12 步动作') && !document.querySelector('#detail-body .policy-loading')"
    )
    assert client.evaluate("state.events.policy.length") == 1
    assert client.evaluate("state.selected.policyCall.sources.length") == 2
    assert "Put the car inside the box" in client.evaluate("$('detail-body').textContent")
    assert "0.4" in client.evaluate("$('detail-body').textContent")
    assert client.evaluate("document.querySelectorAll('#detail-body img').length") == 3
    client.evaluate(
        "[...document.querySelectorAll('#detail-body button')].find(b=>b.textContent==='下一页').click()"
    )
    assert "11–12 / 12" in client.evaluate("$('detail-body').textContent")
    client.evaluate("$('detail-dialog').close()")
    # Explicit null output on reset must not be confused with a pending prediction.
    episode.call("policy", "reset", lambda: None, None, role="vla")
    client.wait("state.events.policy.length === 2")
    client.evaluate("showEvent(state.events.policy[1])")
    client.wait("$('detail-body').textContent.includes('本次重置无数据载荷')")


def test_policy_grouping_keeps_scopes_failures_and_orphans(browser):
    client, _ = browser
    events = []
    for index, (run, episode, kind, data) in enumerate(
        [
            ("a", "one", "call.started", {"input_ref": {"instruction": "first"}}),
            ("a", "two", "call.completed", {"output_ref": [2]}),
            ("b", "one", "call.completed", {"output_ref": [3]}),
            ("a", "one", "call.failed", {"error": "Unavailable"}),
        ]
    ):
        events.append(
            {
                "run_id": run,
                "episode_id": episode,
                "category": "policy",
                "operation_id": "same",
                "event_id": str(index),
                "sequence": index,
                "event": kind,
                "data": data,
            }
        )
    result = client.evaluate(
        f"groupPolicyCalls({json.dumps(events)}, e=>({{status:e.event,images:[]}}))"
    )
    assert len(result) == 3
    failed = next(r for r in result if r["event"] == "call.failed")
    assert failed["data"] == {"input_ref": {"instruction": "first"}, "error": "Unavailable"}
    assert all("input_ref" not in r["data"] for r in result if r != failed)


def test_empty_tool_args_and_direct_call_notes_are_distinct(browser):
    client, _ = browser
    empty = client.evaluate(
        "renderLLMContent({kind:'call',calls:[{name:'plan.read',arguments:{}}]},'run').textContent"
    )
    assert "plan.read" in empty and "本次调用未传入参数" in empty
    direct = client.evaluate(
        "renderLLMContent({kind:'call',name:'pi0_pick',arguments:{prompt:'Pick the car'},note:'Inspect after execution'},'run').textContent"
    )
    assert "Pick the car" in direct and "Inspect after execution" in direct
