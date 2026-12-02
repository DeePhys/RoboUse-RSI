"""General cells: real kernel/bridge/HTTP protocol with explicit model and physics doubles."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from robouse_rsi.config.robot_cells import RobotCellsConfig
from robouse_rsi.context.assembly.image_window import Conversation
from robouse_rsi.core.execution import POLICY_WAIT
from robouse_rsi.execution.code.cells.episode import play
from robouse_rsi.execution.code.native.bridge import Bridge
from robouse_rsi.integrations.models.sam3_multi import candidates

from .fakes import FakeTable
from .test_vision import OutlinesByColour, on_table


def test_image_window_retains_initial_and_text_and_invalidates_signed_thinking():
    c = Conversation("rules", images_max=4, images_low=2)
    img = np.zeros((4, 4, 3), dtype=np.uint8)
    initial = c.picture(img, "initial", pinned=True)
    c.user("task", [initial])
    for i in range(4):
        c.user(f"observation {i}", [c.picture(img, f"step {i}")])
        c.assistant(
            "text stays",
            [],
            [
                {"type": "thinking", "thinking": "native thought", "signature": "sig"},
                {"type": "text", "text": "text stays"},
            ],
        )
    gone = c.trim()
    assert gone == [2, 3, 4]
    assert c.live_counts()[0] == 2
    assert initial.number not in gone
    assert "observation 0" in json.dumps(c.wire())
    assert "text stays" in json.dumps(c.wire())
    assert "signature" not in json.dumps(c.wire())
    assert c.thinking_cleared == 4


def test_candidate_selection_keeps_instances_sorted_and_handles_empty_masks():
    masks = np.zeros((3, 1, 4, 5), dtype=np.uint8)
    masks[0, 0, :2, :2] = 1
    masks[1, 0, 2:, 3:] = 1
    out = candidates(masks, np.array([0.6, 0.9, 0.99]), min_score=0.5, max_masks=8)
    assert [round(x.score, 1) for x in out] == [0.9, 0.6]
    assert out[0].box == (3, 2, 4, 3) and out[0].area == 4
    assert len(candidates(masks, np.array([0.6, 0.9, 0.99]), min_score=0.8, max_masks=1)) == 1


@pytest.mark.parametrize(
    "values",
    [
        {"images_max": 0},
        {"images_low": 30, "images_max": 20},
        {"jpeg_quality": 101},
        {"skill_file": "implicit/task.md"},
        {"cell_cpu_seconds": float("nan")},
        {"model_transport": "codex", "api": "anthropic"},
        {"api": "anthropic", "stream": False},
    ],
)
def test_invalid_configuration_is_rejected_before_launch(values):
    with pytest.raises(ValueError):
        RobotCellsConfig(**values)


def test_missing_geometry_fails_before_robot_host(tmp_path, monkeypatch):
    from robouse_rsi.config import robot_geometry
    from robouse_rsi.execution.code.cells import episode

    monkeypatch.setattr(robot_geometry, "ROBOT_MODEL_ROOT", tmp_path / "missing")

    def forbidden(*args, **kwargs):
        raise AssertionError("Robot host must not start with missing geometry")

    monkeypatch.setattr(episode, "CellContext", forbidden)
    with pytest.raises(FileNotFoundError, match="HexaShell robot geometry is incomplete"):
        play(RobotCellsConfig(), None, tmp_path)


def test_cells_bind_perception_preserve_state_and_feed_back_tool_results(tmp_path, monkeypatch):
    from robouse_rsi.evaluation.records.interaction_records import read_episode_events
    from robouse_rsi.integrations.models import sam3_multi
    from robouse_rsi.runtime.recording import ExperimentRecorder

    table = FakeTable(
        [on_table((0.05, 0.02), (0.05, 0.035, 0.05), label="red block")], step_limit=20
    )
    monkeypatch.setattr(sam3_multi, "LocalCandidates", lambda checkpoint: OutlinesByColour(table))
    requests = []
    codes = [
        "x = 41\nprint(robot.find('head', text='red block'))\nrobot.look('all', tile=True)",
        "print(x + 1)\nprint(robot.wait(2))",
    ]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            i = len(requests)
            name, args = (
                ("python", {"code": codes[i - 1]})
                if i <= 2
                else ("finish", {"status": "keep_partial", "summary": "test"})
            )
            body = {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": f"tool_{i}",
                                    "type": "function",
                                    "function": {"name": name, "arguments": json.dumps(args)},
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            }
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    http_thread = threading.Thread(target=server.serve_forever, daemon=True)
    http_thread.start()
    checkpoint = tmp_path / "checkpoint"
    checkpoint.touch()
    config = RobotCellsConfig(
        base_url=f"http://127.0.0.1:{server.server_port}/v1",
        stream=False,
        sam3_checkpoint=checkpoint,
        max_turns=4,
        max_wall_seconds=60,
        wrap_up_seconds=10,
    )
    bridge = Bridge(poll_s=0.02)

    def observation():
        obs = table.obs()
        return obs

    bridge.update_obs(observation())
    output = tmp_path / "policy"
    output.mkdir()
    recorder = ExperimentRecorder(tmp_path / "run", {})
    episode = recorder.episode()
    results = []
    errors = []

    def policy():
        try:
            with episode.scope():
                results.append(play(config, bridge, output))
        except BaseException as exc:
            errors.append(exc)
            bridge.finish()

    thread = threading.Thread(target=policy, daemon=True)
    thread.start()
    deadline = time.monotonic() + 60
    try:
        while thread.is_alive() and time.monotonic() < deadline:
            actions = bridge.get_action()
            if actions == POLICY_WAIT:
                continue
            if not actions:
                bridge.episode_end(table.verdict())
                break
            for action in actions:
                table.apply(action)
            bridge.update_obs(observation())
        thread.join(10)
        assert not thread.is_alive()
        assert not errors, errors
        assert results[0]["cells"] == 2 and results[0]["status"] == "completed"
        assert table.step == 2
        assert len(requests) == 3
        messages = requests[2]["messages"]
        assert any(m["role"] == "tool" and "42" in m["content"] for m in messages)
        assert all(
            "not available" not in m.get("content", "") for m in messages if m["role"] == "tool"
        )
        assert any(m["role"] == "tool" and "red block" in m["content"] for m in messages)
        assert (
            sum(
                p.get("type") == "image_url"
                for m in requests[1]["messages"]
                for p in m.get("content", [])
                if isinstance(p, dict)
            )
            == 4
        )
        rows = read_episode_events(
            recorder.root / "episodes/episode_000", storage="interactions-v1"
        )
        assert len([r for r in rows if r["event"] == "request.submitted"]) == 3
        receipts = [r for r in rows if r["event"] == "tool_results"]
        assert len(receipts) == 3 and receipts[-1]["data"]["record"]["call_id"] == "tool_3"
        cells = [r for r in rows if r["event"] == "code_policy.cell"]
        assert len(cells[0]["data"]["requested_images"]) == 1
        assert cells[1]["data"]["requested_images"] == []
        assert receipts[0]["data"]["record"]["cell"] == 1
        from robouse_rsi.ui.views.presentation import EventPresentation

        view = EventPresentation(recorder.root).describe(cells[0])
        assert view["cell"]["images_known"] and len(view["cell"]["images"]) == 1
    finally:
        bridge.abandon()
        thread.join(10)
        server.shutdown()
        server.server_close()
        http_thread.join()
        recorder.close()


def test_anthropic_training_preserves_system_images_and_tool_feedback():
    from robouse_rsi.runtime.datasets.dialogues import _messages

    native = {
        "system": [{"type": "text", "text": "robot rules", "cache_control": {"type": "ephemeral"}}],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "task"},
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"},
                    },
                ],
            },
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "c1",
                        "name": "python",
                        "input": {"code": "robot.wait(1)"},
                    }
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "c1", "content": "one step"},
                    {"type": "text", "text": "next observation"},
                ],
            },
        ],
        "tools": [
            {
                "name": "python",
                "input_schema": {"type": "object", "properties": {"code": {"type": "string"}}},
            }
        ],
    }
    messages, options, complete = _messages(native)
    assert complete
    assert messages[0] == {"role": "system", "content": "robot rules"}
    assert messages[1]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,AAAA"
    assert messages[2]["tool_calls"][0]["id"] == "c1"
    assert messages[3] == {"role": "tool", "tool_call_id": "c1", "content": "one step"}
    assert options["tools"][0]["function"]["name"] == "python"
    native["messages"][0]["content"].append({"type": "unknown"})
    assert _messages(native)[2] is False
