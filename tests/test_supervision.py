"""Exercise the real supervisor and CLI against deterministic HTTP test doubles.

The doubles do not establish model quality or simulator task success. They make
screen/judge/repair/verification ordering and privilege boundaries observable.
"""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

import pytest

from robouse_rsi.config.runtime import Settings
from robouse_rsi.config.supervision import SupervisionConfig
from robouse_rsi.evaluation.detection import screener
from robouse_rsi.evaluation.detection.types import DetectionInput
from robouse_rsi.runtime.launch.supervision import SupervisorLoop

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "RISK: -1\nWHY: bad",
        "RISK: 11\nWHY: bad",
        "RISK: 1.5\nWHY: bad",
        "RISK: 2",
        "RISK: 2\nRISK: 8\nWHY: ambiguous",
    ],
)
def test_invalid_screen_replies_request_review(text):
    service = Mock()
    service.call.return_value = {"choices": [{"message": {"content": text}}]}
    result = screener.detect(
        DetectionInput("open door", {}, image=b"png"), service=service, retries=0
    )
    assert result.detected is None and result.source == "fail_closed"
    assert result.status == "error" and result.confidence is None
    assert result.details["risk"] is None


def test_screen_service_and_family_rules(monkeypatch):
    monkeypatch.delenv("SCREEN_TASK_NAME", raising=False)
    monkeypatch.setenv("SCREEN_RULE_ROWS", "1")
    service = Mock()
    service.call.return_value = {
        "choices": [{"message": {"content": "<think>RISK: 9</think>\nRISK: 1\nWHY: steady motion"}}]
    }
    result = screener.detect(
        DetectionInput("handover block", {}, image=b"png", metadata={"family": "robotwin"}),
        service=service,
    )
    assert not result.detected
    messages = service.call.call_args.args[0]
    assert "normalized" in messages[0]["content"]
    assert "Franka Panda" not in messages[0]["content"]
    assert service.call.call_args.kwargs["operation"] == "generate"
    from robouse_rsi.config.detection import ScreeningSettings

    assert not screener.telemetry_rule(
        "1 0-10 (0,0,0) (0,0,0) 0 / 1\n2 10-20 (0,0,0) (0,0,0) 1 / 1",
        "handover",
        "robotwin",
        settings=ScreeningSettings(rule_rows=1),
    )
    from robouse_rsi.config.detection import ScreeningSettings

    assert screener.telemetry_rule(
        "2 10-20 (0,0,0) (0,0,0) 0 / 1",
        "handover",
        "robotwin",
        settings=ScreeningSettings(rule_rows=1),
    )
    assert not screener.telemetry_rule("1 0-10 [0,0,0] [0,0,0] 1 1 0", "OpenSingleDoor")


@pytest.mark.parametrize("family", ["pi05", "cosmos", "robotwin"])
def test_supervisor_resource_preflight_and_actual_driver_startup(family, tmp_path):
    settings = Settings(family=family)
    loop = SupervisorLoop(settings, supervision=SupervisionConfig())
    assert loop.preflight()["ok"]
    assert Path(loop.command()[1]).is_file()
    (tmp_path / "robouse_rsi").symlink_to(ROOT / "robouse_rsi", target_is_directory=True)
    env = {
        **loop.environment(),
        "JUDGE_REPO_ROOT": str(tmp_path),
        "ROBOUSE_RSI_SUPERVISION_PREFLIGHT": "1",
        "FAMILY_OVERRIDE": family,
    }
    completed = subprocess.run(
        ["bash", str(ROOT / "robouse_rsi/runtime/launch/supervision_lane.sh"), "0"],
        env=env,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout)["async_mode"] == 2
    assert not (tmp_path / "runs").exists()


def test_preflight_rejects_missing_examples_and_async_cli_agent(tmp_path):
    settings = Settings(one_shot=True, environment={"FEWSHOT_BANK": str(tmp_path / "missing")})
    assert not SupervisorLoop(settings).preflight()["ok"]
    with pytest.raises(ValueError, match="requires qwen or api"):
        SupervisorLoop(Settings(engine="codex"), supervision=SupervisionConfig())
    with pytest.raises(ValueError, match="every pending window"):
        SupervisionConfig(max_ahead=3).validate("qwen")


class ProtocolFixture:
    def __init__(self, mode):
        self.mode = mode
        self.window = 0
        self.executed = []
        self.calls = []
        self.prompts = []
        self.screen_calls = 0
        self.judge_calls = 0
        self.down_once = False
        self.repaired = False
        self.first_screen = threading.Event()
        self.second_advance = threading.Event()
        self.overlap = False
        self.first_review_windows = None
        self.frame = [[[80, 120, 160] for _ in range(8)] for _ in range(8)]

    def dispatch(self, path, body):
        if path == "/v1/chat/completions":
            messages = body["messages"]
            self.prompts.append(messages)
            if body.get("max_tokens") == 120:
                self.screen_calls += 1
                if self.mode == "bounded" and self.screen_calls == 1:
                    self.first_screen.set()
                    self.overlap = self.second_advance.wait(timeout=5)
                    self.first_review_windows = self.window
                risk = 1 if self.mode in ("normal", "bounded") or self.repaired else 8
                text = f"RISK: {risk}\nWHY: test observation"
            else:
                self.judge_calls += 1
                if self.mode == "invalid":
                    text = "not a verdict"
                elif self.judge_calls == 1:
                    text = json.dumps(
                        {
                            "verdict": "intervene",
                            "diagnosis": "stalled",
                            "expect": "hand moves forward",
                            "plan": [{"op": "nudge", "dxyz": [0.01, 0, 0]}],
                        }
                    )
                elif self.judge_calls == 2:
                    text = json.dumps(
                        {"result": "fixed", "plan": [], "reason": "correction completed"}
                    )
                else:
                    # Try another repair in the verification-only window: it must be blocked.
                    text = json.dumps(
                        {
                            "verdict": "intervene",
                            "diagnosis": "verify",
                            "plan": [{"op": "nudge", "dxyz": [0.01, 0, 0]}],
                        }
                    )
            return {
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 20},
            }
        method = body["method"]
        self.calls.append(method)
        if method == "harness_quit":
            self.down_once = True
        elif method == "harness_env_meta":
            if self.down_once:
                self.down_once = False
                return {"ok": False, "error": "fixture restarting"}
        elif method == "harness_episode_begin":
            self.window = 0
            return {
                "ok": True,
                "result": {
                    "ok": True,
                    "instruction": "Open the door",
                    "total_chunks": 4,
                    "max_steps": 100,
                },
            }
        elif method == "harness_advance":
            self.window += 1
            if self.mode == "bounded" and self.window == 2:
                self.first_screen.wait(timeout=5)
                self.second_advance.set()
            done = self.window >= (6 if self.mode == "bounded" else 4)
            chunk = {
                "chunk": self.window,
                "t": [(self.window - 1) * 10, self.window * 10],
                "cmd_dpos_cm": [1, 0, 0],
                "cmd_drot_rad": [0, 0, 0],
                "cmd_gripper": 0,
                "moved_cm": 1,
                "width_mm": 40,
                "eef_to": [0.3, 0, 0.5],
            }
            return {
                "ok": True,
                "result": {
                    "done": done,
                    "task_success": done,
                    "committed_timestep": self.window * 10,
                    "max_steps": 100,
                    "frames": [dict.fromkeys(("primary", "secondary", "wrist"), self.frame)],
                    "frame_steps": [self.window * 10],
                    "telemetry": {"chunks": [chunk], "eef_now": [0.3, 0, 0.5], "width_mm": 40},
                    "truth": {"oracle_secret": "MUST_NOT_REACH_MODEL"},
                },
            }
        elif method == "execute_plan":
            self.executed.extend(body["kwargs"]["plan"])
            self.repaired = True
            return {
                "ok": True,
                "result": {
                    "executed": [
                        {
                            "op": "nudge",
                            "step": 1,
                            "eef_after": [0.31, 0, 0.5],
                            "moved_cm": 1,
                            "width_mm": 40,
                        }
                    ],
                    "stop_reason": "completed",
                    "remaining": [],
                    "actions_used": 1,
                    "state": {"policy_steps_left": 70},
                    "frames": dict.fromkeys(("primary", "secondary", "wrist"), self.frame),
                },
            }
        elif method == "harness_close_action_budget":
            return {"ok": True, "result": {"actions_used": len(self.executed), "resets": 0}}
        return {"ok": True, "result": {"ok": True}}


@pytest.fixture
def protocol_server():
    servers = []

    def start(state):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                data = json.dumps(state.dispatch(self.path, body)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except BrokenPipeError:
                    pass  # the policy may finish and cancel an in-flight screen

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append((server, thread))
        return server.server_port

    yield start
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize("mode", ["normal", "repair", "invalid", "bounded"])
def test_real_driver_screen_repair_verify_and_no_oracle_leak(mode, tmp_path, protocol_server):
    state = ProtocolFixture(mode)
    port = protocol_server(state)
    lane = 0
    (tmp_path / "robouse_rsi").symlink_to(ROOT / "robouse_rsi", target_is_directory=True)
    run_root = tmp_path / "runs/robocasa-test-supervised-policy/20261104-143052-s0"
    queue = run_root / "queue/episodes_pi05.txt"
    queue.parent.mkdir(parents=True)
    queue.write_text("OpenSingleDoor:0:0\n")
    env = {
        **os.environ,
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        "PYTHONPATH": str(ROOT),
        "JUDGE_REPO_ROOT": str(tmp_path),
        "FAMILY_OVERRIDE": "pi05",
        "ROBOUSE_RSI_RUN_DIRECTORY": str(run_root),
        "ROBOUSE_RSI_QUEUE_DIRECTORY": str(queue.parent),
        "NGPU": "1",
        "TARGET": "1",
        "WINDOW": "1",
        "ON_POD": "1",
        "SIM_HOST": "127.0.0.1",
        "SIM_PORT_BASE": str(port),
        "SIM_MANAGED": "1",
        "ENGINE": "qwen",
        "MODEL": "fixture",
        "QWEN_HOST": "127.0.0.1",
        "SCREENER_HOST": "127.0.0.1",
        "QWEN_PORTS": str(port),
        "SCREEN": "1",
        "SCREEN_CONFIRM2": "1",
        "ASYNC_SCREEN": "2" if mode == "bounded" else "0",
        "ASYNC_K": "1",
        "SKIP_CONTROL": "1",
        "CTRL_ONLY": "0",
        "ALLOW_RESET": "0",
        "MAX_RESETS": "0",
        "MAX_INTERVENTIONS": "2",
        "INTERVENE_BUDGET": "8",
        "PLAN_ROUNDS": "2",
        "LEARN": "0",
        "FEWSHOT": "0",
        "FIRST_IV_FRAC": "0",
        "LATE_IV_FRAC": "0",
        "QWEN_REPAIR_THINK": "0",
        "JUDGE_DEADLINE": "20",
        "ACT_DEADLINE": "20",
    }
    completed = subprocess.run(
        ["bash", str(ROOT / "robouse_rsi/runtime/launch/supervision_lane.sh"), str(lane)],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if mode == "invalid":
        assert completed.returncode == 6, completed.stdout + completed.stderr
        assert not state.executed
    else:
        assert completed.returncode == 0, completed.stdout + completed.stderr
        result = json.loads((run_root / "results.jsonl").read_text())
        assert result["supervision_backend"] == "paired_supervision"
        assert result["treatment_success"]
        if mode == "bounded":
            assert state.overlap and state.first_review_windows == 2
            assert state.judge_calls == 0 and not state.executed
            assert result["async"] == 1 and result["async_skipped"] == 0
            assert result["adv_windows"] == 6
        elif mode == "normal":
            assert state.screen_calls == 3
            assert state.judge_calls == 0 and not state.executed
        else:
            assert state.screen_calls == 2  # verification bypasses screening even if now normal
            assert state.judge_calls == 3
            assert len(state.executed) == 1 and result["interventions"] == 1
            assert any(event.get("verify_blocked") == 1 for event in result["events"])
            assert state.calls.index("harness_open_action_budget") < state.calls.index(
                "execute_plan"
            )
            assert "reset_window" not in state.calls
    assert "MUST_NOT_REACH_MODEL" not in json.dumps(state.prompts)


def test_one_shot_preflight_requires_approved_example_and_allows_policy_fallback(tmp_path):
    example = tmp_path / "cosmos/OpenSingleDoor/sample"
    example.mkdir(parents=True)
    notes = example / "notes.json"
    notes.write_text('{"approved": false}')
    (example / "exemplar.txt").write_text("A recorded repair example")
    loop = SupervisorLoop(
        Settings(family="pi05", one_shot=True, environment={"FEWSHOT_BANK": str(tmp_path)})
    )
    assert not loop.preflight()["ok"]
    notes.write_text('{"approved": true}')
    assert loop.preflight()["ok"]
    twin = SupervisorLoop(
        Settings(family="robotwin", one_shot=True, environment={"FEWSHOT_BANK": str(tmp_path)})
    )
    assert not twin.preflight()["ok"]  # tabletop tasks cannot borrow kitchen demonstrations


def test_result_summary_counts_model_call_duration_once(tmp_path):
    # Execute the actual result writer with both response and Codex audit files.
    # Audit metadata repeats duration_ms and must not count as another model call.
    for name, duration in (
        ("judge_w1", 1100),
        ("judge_w2", 2200),
        ("act_w2_a1_r0", 3300),
        ("act1/session/exec_1", 4400),
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in (".json", ".call.json"):
            path.with_suffix(suffix).write_text(json.dumps({"duration_ms": duration}))
    (tmp_path / "screen_w1.json").write_text('{"dt": 0.5}')
    script = (ROOT / "robouse_rsi/runtime/launch/supervision_lane.sh").read_text()
    writer = script.rsplit("<< 'PY' >> $RESULTS\n", 1)[1].split("\nPY", 1)[0]
    arguments = [
        "cell",
        "OpenSingleDoor",
        "500",
        "0",
        "None",
        "False",
        "2",
        "1",
        "[]",
        "1",
        "0",
        "pi05",
        "0",
        "0",
        "1",
        "-1",
        "30",
        str(tmp_path),
        "0",
        "0",
    ]
    completed = subprocess.run(
        [sys.executable, "-", *arguments],
        input=writer,
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
    )
    result = json.loads(completed.stdout)
    assert result["model_s"] == pytest.approx(11.0)
    assert result["screen_s"] == pytest.approx(0.5)
