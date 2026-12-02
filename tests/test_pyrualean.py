"""Migrated cells and process transport, with explicit model/physics/SAM3 test doubles."""

import json
import os
import socket
import struct
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from robouse_rsi.config.pyrualean import PyRUALeanConfig
from robouse_rsi.config.python_cells_source import COMMIT, verify_source
from robouse_rsi.integrations.benchmarks.observations.python_cells import (
    ACTION,
    CAMERAS,
    joint_action,
    public_observation,
)
from robouse_rsi.integrations.transport.native_policy import MAX_MESSAGE, receive, send
from robouse_rsi.orchestration.registry import builtin_workflows

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "robouse_rsi/config"


@pytest.fixture
def upstream():
    if not (SOURCE / "pyrualean.py").is_file():
        pytest.skip("Packaged Python cells configuration is missing")
    for name in ("httpx", "PIL", "scipy"):
        pytest.importorskip(name)


def test_method_context_and_action_order():
    method = builtin_workflows().build({"name": "native_policy"}, context_kind="native_policy")
    calls = []
    method.run(
        SimpleNamespace(
            start=lambda: calls.append("start"),
            ended=lambda: "execute" in calls,
            next_action=lambda: {},
            execute=lambda action: calls.append("execute"),
            finish=lambda: calls.append("finish"),
        )
    )
    assert calls == ["start", "execute", "finish"]
    with pytest.raises(ValueError, match="different runtime context"):
        builtin_workflows().build({"name": "native_policy"}, context_kind="shell")


@pytest.mark.parametrize(
    "settings",
    [
        {"max_turns": 0},
        {"max_turns": True},
        {"max_wall_seconds": float("nan")},
        {"max_tokens": -1},
        {"wrap_up_seconds": 0},
        {"api_key_env": "not-a-variable"},
        {"base_url": "https://name:password@example.com/v1"},
        {"base_url": "https://example.com/v1?key=example"},
        {"model": ""},
        {"instructions": ["not a string"]},
    ],
)
def test_invalid_config(settings):
    with pytest.raises(ValueError):
        PyRUALeanConfig(**settings)


def test_config_relative_paths_and_no_embedded_credentials(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"policy_python": "bin/python"}))
    config = PyRUALeanConfig.load(path)
    assert config.policy_python == tmp_path / "bin/python"
    path.write_text('{"api_key": "test-value"}')
    with pytest.raises(ValueError, match="Unknown"):
        PyRUALeanConfig.load(path)


def test_owned_source_provenance(upstream, monkeypatch):
    before = list(sys.path)
    assert verify_source()["implementation"] == "robouse_rsi"
    assert verify_source()["commit"] == COMMIT
    assert sys.path == before
    assert "pyrualean" not in sys.modules


class FakeEnv:
    """Joint-target test environment; does not simulate manipulation or grant task success."""

    def __init__(self, limit=50):
        self.take_action_cnt, self.env_seeds = [0], [3]
        self.step_lim, self.eval_seed = limit, 2
        self.control_freq = 25
        self.success = [True]
        self.state = {key: np.zeros(size) for key, size in ACTION.items()}
        self.state.update(left_ee_joint_state=np.ones(1), right_ee_joint_state=np.ones(1))
        self.reward_manager = SimpleNamespace(get_reward=lambda final_check: [0.0])
        self.setup = []
        self.eval_one_episode = lambda: None

    def get_obs(self):
        import robouse_rsi.robotics.motion.x5_kinematics as kin

        state = dict(self.state)
        for arm in ("left", "right"):
            frame = kin.fk(arm, state[f"{arm}_arm_joint_state"])
            state[f"{arm}_ee_pose"] = np.r_[frame[:3, 3], kin.quat_wxyz(frame[:3, :3])]
        return {
            "instruction": "Test the public robot interface.",
            "state": state,
            "vision": {
                camera: {
                    "color": np.full((48, 64, 3), 64, dtype=np.uint8),
                    "depth": np.ones((48, 64)),
                    "intrinsic_matrix": np.eye(3),
                }
                for camera in CAMERAS
            },
            "additional_info": {"private_score": 100},
            "object_poses": {"private": [1, 2, 3]},
        }

    def take_action(self, action):
        assert not self.is_episode_end()
        self.state.update({key: np.array(value) for key, value in joint_action(action).items()})
        self.take_action_cnt[0] += 1

    def is_episode_end(self):
        if self.take_action_cnt[0] >= self.step_lim:
            self.success[0] = False
        return not self.success[0]

    def run_eval(self):
        self.setup.append("native_setup")
        self.eval_one_episode()
        self.setup.append("native_report")
        self.save_dir.mkdir(parents=True)
        (self.save_dir / "_result.json").write_text(
            json.dumps({"details": {"0": {"layout_id": 3, "success": False, "score": 0.25}}})
        )


def test_observation_excludes_depth_calibration_truth_and_extra_metadata(upstream):
    obs = public_observation(FakeEnv().get_obs(), {"step": 0})
    assert set(obs) == {"instruction", "state", "vision", "additional_info"}
    assert obs["additional_info"] == {"execution": {"step": 0}}
    for camera in obs["vision"].values():
        assert set(camera) == {"color"}
    assert set(obs["state"]) == set(ACTION) | {"left_ee_pose", "right_ee_pose"}


@pytest.mark.parametrize("change", ["extra", "shape", "nonfinite", "missing"])
def test_invalid_actions_never_reach_native_environment(change):
    action = {key: [0.0] * size for key, size in ACTION.items()}
    if change == "extra":
        action["left_ee_pose"] = [0] * 7
    elif change == "shape":
        action["left_arm_joint_state"] = [0] * 7
    elif change == "nonfinite":
        action["left_arm_joint_state"][0] = float("nan")
    else:
        action.pop("right_ee_joint_state")
    with pytest.raises(ValueError):
        joint_action(action)


def test_socket_numpy_roundtrip_and_size_limit():
    left, right = socket.socketpair()
    try:
        value = np.zeros((48, 64, 3), dtype=np.uint8)
        send(left, {"image": value})
        np.testing.assert_array_equal(receive(right)["image"], value)
        left.sendall(struct.pack("!I", MAX_MESSAGE + 1))
        with pytest.raises(ValueError, match="exceeds"):
            receive(right)
    finally:
        left.close()
        right.close()


def configuration(tmp_path, **settings):
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "policy_python": sys.executable,
                "max_wall_seconds": 30,
                "wrap_up_seconds": 5,
                **settings,
            }
        )
    )
    return path


@pytest.mark.parametrize("custom_template", [False, True])
def test_real_worker_capture_has_no_actions_or_score(upstream, tmp_path, custom_template):
    from robouse_rsi.execution.code.native.pyrualean import run

    env, output = FakeEnv(), tmp_path / "capture"
    template = tmp_path / "controller.md"
    template.write_text("Custom method strategy.\n{{execution}}\n{{api}}\n{{knowledge}}\n{{task}}")
    result = run(
        env,
        configuration(
            tmp_path,
            instructions="Use explicit policy subgoals.",
            prompt_file="controller.md" if custom_template else None,
        ),
        output,
        task="fold_clothes",
        capture_only=True,
    )
    assert result["completed"] and not result["scored"] and result["success"] is None
    assert result["steps"] == 0 and result["actions"] == 0
    assert not (output / "actions.jsonl").exists()
    assert (output / "upstream/card/cam_head.png").is_file()
    prompt = (output / "upstream/prompt.txt").read_text()
    assert "robo" in prompt and "Test the public robot interface." in prompt
    assert prompt.startswith("Custom method strategy.") == custom_template
    assert "# Experiment instructions\n\nUse explicit policy subgoals." in prompt
    pid = json.loads((output / "policy-process.json").read_text())["pid"]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


@contextmanager
def scripted_endpoint(calls, *, error=False):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            index = len(requests) - 1
            if error:
                status, response = 400, {"error": {"message": "scripted provider failure"}}
            else:
                assert self.path == "/v1/chat/completions"
                name, arguments = calls[min(index, len(calls) - 1)]
                status, response = (
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "id": f"call{index}",
                                            "type": "function",
                                            "function": {
                                                "name": name,
                                                "arguments": json.dumps(arguments),
                                            },
                                        }
                                    ],
                                },
                                "finish_reason": "tool_calls",
                            }
                        ],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 2},
                    },
                )
            data = json.dumps(response).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def fake_sam3_worker(upstream, monkeypatch):
    """Only replace SAM3 in a test subprocess; actual bridge, cells, HTTP agent and IK run."""
    import robouse_rsi.execution.code.native.controller as runtime

    original = runtime.owned_process
    bootstrap = """
import sys
from robouse_rsi.config.pyrualean import PyRUALeanConfig
from robouse_rsi.integrations.models import sam3_local
import numpy as np
class FakeSam3:
    def segment(self, image, **kwargs):
        mask = np.zeros(image.shape[:2], dtype=bool)
        mask[10:20, 20:30] = True
        return sam3_local.Segmented(True, score=1.0, box=[20,10,30,20], mask=mask)
sam3_local.shared = lambda **kwargs: FakeSam3()
from robouse_rsi.cli.commands.pyrualean import worker
raise SystemExit(worker(sys.argv[1:]))
"""

    @contextmanager
    def process(command, **kwargs):
        assert command[2:5] == ["-m", "robouse_rsi.cli.main", "pyrualean-worker"]
        with original([command[0], "-u", "-c", bootstrap, *command[5:]], **kwargs) as proc:
            yield proc

    monkeypatch.setattr(runtime, "owned_process", process)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")


def test_cells_http_motion_and_native_reporting(fake_sam3_worker, tmp_path):
    from robouse_rsi.execution.code.native.pyrualean import run_native

    checkpoint = tmp_path / "fake-sam3.pt"
    checkpoint.touch()
    calls = [
        ("python", {"code": "remembered = 7\nprint(robo.state())\nrobo.show('cam_head')"}),
        (
            "python",
            {
                "code": "assert remembered == 7\nprint(robo.segment('test object'))\nprint(robo.set_gripper('left', robo.CLOSE))"
            },
        ),
        ("python", {"code": "print(robo.move_to([-0.3, -0.18, 1.0], arm='left', pitch=0, yaw=0))"}),
        (
            "finish",
            {"status": "success", "summary": "Test model claims success; benchmark must disagree."},
        ),
    ]
    with scripted_endpoint(calls) as (endpoint, requests):
        config = configuration(tmp_path, base_url=endpoint, sam3_checkpoint=str(checkpoint))
        env = FakeEnv(limit=50)
        env.save_dir = tmp_path / "native"
        output = tmp_path / "episode"
        result = run_native(env, config, output, task="fold_clothes_random")
    assert result["completed"] and result["scored"] and result["success"] is False
    assert result["native_score"] == 25
    assert env.setup == ["native_setup", "native_report"]
    from robouse_rsi.evaluation.records.experiments import events

    rows = list(events(output, resolve=True))
    actions = [
        {"action": row["data"]["action"], "step_after": row["data"]["next_observation"]["step"]}
        for row in rows
        if row["event"] == "robot.transition"
    ]
    assert 2 < len(actions) == result["steps"] <= 50
    assert [a["step_after"] for a in actions] == list(range(1, result["steps"] + 1))
    assert all(set(a["action"]) == set(ACTION) for a in actions)
    assert all(a["action"]["right_arm_joint_state"] == [0] * 6 for a in actions)
    exchanges = [row for row in rows if row["event"] == "request.submitted"]
    assert len(exchanges) == 4
    assert "AssertionError" not in json.dumps([row["data"] for row in exchanges])
    assert not (output / "upstream").exists()
    assert not list(output.rglob("*.jsonl"))
    assert any(abs(v) > 0.01 for a in actions for v in a["action"]["left_arm_joint_state"])
    assert len(requests) == 4
    from acceptance_records import check_products

    check_products(output, method="pyrualean", frames=result["steps"], cameras=3)
    assert {x["function"]["name"] for x in requests[0]["tools"]} == {"python", "finish"}
    assert requests[0]["reasoning_effort"] == "high"
    assert requests[0]["max_tokens"] == 8192
    policy = next(row["data"] for row in rows if row["event"] == "code_policy.result")
    assert policy["generation"]["input_tokens"] == 40
    assert policy["env_steps_total"] == result["steps"]
    dependencies = next(row["data"] for row in rows if row["event"] == "code_policy.dependencies")
    assert dependencies["sam3_checkpoint"]["bytes"] == 0  # explicit test double
    assert len(dependencies["sam3_checkpoint"]["sha256"]) == 64

    # Canonical records preserve the actual wire history and final tool feedback.
    assert [row["data"]["body"] for row in exchanges] == requests
    tool_events = [row["data"]["record"] for row in rows if row["event"] == "tool_results"]
    assert len(tool_events) == 4
    assert tool_events[-1]["tool"] == "finish"
    assert tool_events[0]["returned_images"]
    from robouse_rsi.evaluation.records.dataset_paths import dataset_directory

    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["recording"]["primary"] == "dual-v1"
    data = manifest["datasets"]["episode_000"]
    assert len(data["robot"]) == 1
    robot = dataset_directory(output) / data["robot"][0]["path"]
    info = json.loads((robot / "meta/info.json").read_text())
    assert info["codebase_version"] == "v3.0" and info["fps"] == 25
    assert info["total_frames"] == result["steps"]
    cameras = {name for name in info["features"] if name.startswith("observation.images.")}
    assert cameras == {
        "observation.images.overview",
        "observation.images.left_hand",
        "observation.images.right_hand",
    }
    assert len(list((robot / "videos").rglob("*.mp4"))) == 3
    assert data["llm_samples"] == 4
    samples = json.loads((dataset_directory(output) / data["llm_file"]).read_text())
    index = json.loads((dataset_directory(output) / data["llm_index"]).read_text())
    assert len(samples) == 4
    assert all(item["training"]["eligible"] for item in index["samples"])
    assert samples[-1]["conversations"][-1]["from"] == "function_call"
    assert "finish" in samples[-1]["conversations"][-1]["value"]


def test_provider_failure_is_unscored_with_no_native_report(fake_sam3_worker, tmp_path):
    from robouse_rsi.execution.code.native.pyrualean import run_native

    checkpoint = tmp_path / "fake-sam3.pt"
    checkpoint.touch()
    with scripted_endpoint([], error=True) as (endpoint, _):
        config = configuration(tmp_path, base_url=endpoint, sam3_checkpoint=str(checkpoint))
        env = FakeEnv()
        env.save_dir = tmp_path / "native"
        output = tmp_path / "episode"
        with pytest.raises(RuntimeError, match="policy failed"):
            run_native(env, config, output, task="fold_clothes")
    result = json.loads((output / "result.json").read_text())
    assert result["execution"]["status"] == "error"
    assert result["task"]["success"] is None
    assert env.take_action_cnt[0] == 0
    assert not (env.save_dir / "_result.json").exists()
    from robouse_rsi.evaluation.records.experiments import events

    rows = list(events(output, resolve=True))
    assert not any(row["event"] == "robot.transition" for row in rows)
    assert any(row["event"] == "call.failed" and row["category"] == "llm" for row in rows)


@pytest.mark.parametrize(
    "limit,max_turns,expected_steps,expected_status",
    [
        (2, 10, 2, "completed"),
        (50, 1, 0, "call_budget"),
    ],
)
def test_native_and_cell_budgets_preserve_last_step(
    fake_sam3_worker, tmp_path, limit, max_turns, expected_steps, expected_status
):
    from robouse_rsi.execution.code.native.pyrualean import run_native

    checkpoint = tmp_path / "fake-sam3.pt"
    checkpoint.touch()
    code = "print(robo.state())" if max_turns == 1 else "robo.set_gripper('left', robo.CLOSE)"
    with scripted_endpoint([("python", {"code": code})]) as (endpoint, _):
        config = configuration(
            tmp_path, base_url=endpoint, sam3_checkpoint=str(checkpoint), max_turns=max_turns
        )
        env = FakeEnv(limit=limit)
        env.save_dir = tmp_path / "native"
        output = tmp_path / "episode"
        result = run_native(env, config, output, task="fold_clothes")
    assert result["steps"] == expected_steps and result["status"] == expected_status
    assert result["completed"] and result["scored"] and result["success"] is False
    from robouse_rsi.evaluation.records.experiments import events

    rows = list(events(output, resolve=True))
    policy = next(row["data"] for row in rows if row["event"] == "code_policy.result")
    assert policy["env_steps_total"] == expected_steps
    assert len([r for r in rows if r["event"] == "robot.transition"]) == expected_steps


def test_noncooperative_cell_is_bounded_and_worker_reaped(fake_sam3_worker, tmp_path):
    from robouse_rsi.execution.code.native.pyrualean import run

    checkpoint = tmp_path / "fake-sam3.pt"
    checkpoint.touch()
    output = tmp_path / "episode"
    started = time.monotonic()
    with scripted_endpoint([("python", {"code": "while True: pass"})]) as (endpoint, requests):
        config = configuration(
            tmp_path, base_url=endpoint, sam3_checkpoint=str(checkpoint), max_wall_seconds=2
        )
        with pytest.raises(TimeoutError):
            run(FakeEnv(), config, output, task="fold_clothes")
    assert requests and time.monotonic() - started < 6
    result = json.loads((output / "result.json").read_text())
    assert result["steps"] == 0 and not result["scored"] and result["success"] is None
    pid = json.loads((output / "policy-process.json").read_text())["pid"]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_dispatch_cannot_replay_an_action(upstream, tmp_path):
    from robouse_rsi.execution.code.native.pyrualean import PyRUALeanContext

    context = PyRUALeanContext(FakeEnv(), configuration(tmp_path), tmp_path, "fold_clothes")
    action = {key: [0] * size for key, size in ACTION.items()}
    context.pending = action
    context.call = lambda *args, **kwargs: None
    context.execute(action)
    with pytest.raises(ValueError, match="unexecuted"):
        context.execute(action)
    assert context.step == 1


def test_deadline_prevents_dispatch(upstream, tmp_path):
    from robouse_rsi.execution.code.native.pyrualean import PyRUALeanContext

    context = PyRUALeanContext(FakeEnv(), configuration(tmp_path), tmp_path, "fold_clothes")
    context.deadline = time.monotonic() - 1
    with pytest.raises(TimeoutError):
        context.call("action")
    assert context.step == 0


def test_cli_dry_run_uses_requested_seed_variant_and_joint_workflow(upstream, capsys):
    from robouse_rsi.cli.main import main

    assert (
        main(
            [
                "pyrualean",
                "--task",
                "fold_clothes",
                "--variant",
                "random",
                "--seed",
                "2",
                "--layout",
                "4",
                "--max-steps",
                "10",
                "--dry-run",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["task"] == "fold_clothes_random" and result["seed"] == 2
    command = result["command"]
    assert command[command.index("--rollout") + 1] == "pyrualean"
    assert command[command.index("--max-steps") + 1] == "10"


def test_failed_http_exchange_preserves_provider_body_without_a_training_target(tmp_path):
    from robouse_rsi.evaluation.records.experiments import events
    from robouse_rsi.execution.code.native.model import recorded_transport
    from robouse_rsi.runtime.datasets.dialogues import dialogue
    from robouse_rsi.runtime.recording import ExperimentRecorder

    recorder = ExperimentRecorder(tmp_path / "provider-error", {"recording": {"primary": "logs"}})
    ep = recorder.episode()
    body = {"error": {"code": "insufficient_quota", "message": "test quota error"}}
    with ep.scope():
        status, response = recorded_transport(None, lambda *_: (429, body))(
            "http://local-test.invalid/v1/chat/completions",
            {"model": "test", "messages": [{"role": "user", "content": "test"}]},
            5,
        )
    assert status == 429 and response == body
    rows = list(events(recorder.root, category="llm", resolve=True))
    assert next(r["data"]["body"] for r in rows if r["event"] == "response.received") == body
    assert dialogue(rows, {})["training"]["eligible"] is False
    ep.finish("infrastructure_error")
    recorder.finish("infrastructure_error")
    recorder.close()


def test_codex_transport_preserves_logical_history_and_tool_contracts(tmp_path, monkeypatch):
    from robouse_rsi.integrations.providers import tool_codex
    from robouse_rsi.integrations.providers.code_chat import codex_transport

    calls = []

    class Client:
        def __init__(self, *, config, env):
            assert config["reasoning_effort"] == "xhigh"
            assert env["L3_INSPECT_CODEX_DIR"] == str(tmp_path)

        def complete(self, messages, tools):
            calls.append((messages, tools, self.timeout_s))
            return {"choices": [{"message": {"tool_calls": []}}]}

    monkeypatch.setattr(tool_codex, "CodexAgentClient", Client)
    post = codex_transport(model="test-model", effort="xhigh", directory=tmp_path)
    history = [
        {"role": "user", "content": "task"},
        {"role": "tool", "tool_call_id": "a", "content": "value = 3"},
    ]
    specs = [{"type": "function", "function": {"name": "python", "parameters": {"type": "object"}}}]
    status, response = post("unused", {"messages": history, "tools": specs}, 17)
    assert status == 200 and response["choices"]
    assert calls == [(history, specs, 17)]


def test_codex_recording_uses_provider_events_not_a_second_http_exchange(monkeypatch):
    from robouse_rsi.execution.code.native import model

    events = []
    monkeypatch.setattr(model, "current_sink", lambda: None)
    monkeypatch.setattr(model, "record_evidence", lambda *args, **kw: events.append(args))
    response = {"choices": [{"message": {"content": "done"}}]}
    post = model.recorded_transport(None, lambda *_: (200, response), provider="codex")
    assert post("unused", {"model": "test"}, 1) == (200, response)
    assert events == []  # native Codex adapter owns actual request/response evidence
    with pytest.raises(ValueError, match="explicitly"):
        model.recorded_transport(None, provider="codex")


def test_explicit_model_transports_reject_unsupported_variants():
    assert PyRUALeanConfig().model_transport == "http"
    assert PyRUALeanConfig(model_transport="codex", reasoning_effort="xhigh")
    with pytest.raises(ValueError, match="model_transport"):
        PyRUALeanConfig(model_transport="unknown")
    with pytest.raises(ValueError, match="Codex requires"):
        PyRUALeanConfig(model_transport="codex", reasoning_effort="minimal")


@pytest.mark.parametrize("limit,expected", [(20, 3), (2, 2)])
def test_cells_delegate_policy_across_process_and_export_instructions(
    fake_sam3_worker, tmp_path, limit, expected
):
    from robouse_rsi.evaluation.records.dataset_paths import dataset_directory
    from robouse_rsi.evaluation.records.experiments import events
    from robouse_rsi.execution.code.native.pyrualean import run_native
    from robouse_rsi.integrations.transport.http_rpc import HttpRpcServer
    from robouse_rsi.integrations.transport.policy import dispatch_for

    env = FakeEnv(limit=limit)
    env.save_dir = tmp_path / "native"
    checkpoint = tmp_path / "fake-sam3.pt"
    checkpoint.touch()

    class Policy:
        def __init__(self):
            self.inputs, self.resets = [], 0

        def reset(self):
            self.resets += 1

        def update_obs(self, observation):
            self.inputs.append(observation)

        def get_action(self):
            # Explicit stand-in: protocol and actual controller tested, no learned weights.
            return [{k: np.zeros(n) for k, n in ACTION.items()} for _ in range(2)]

    policy = Policy()
    server = HttpRpcServer(("127.0.0.1", 0), dispatch_for(policy))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    calls = [
        (
            "python",
            {
                "code": "target = 'the test object'\npick = robo.pi0_pick('Pick up ' + target, max_chunks=2)\nprint(pick)"
            },
        ),
        ("finish", {"status": "failure", "summary": "bounded policy interface check"}),
    ]
    try:
        with scripted_endpoint(calls) as (endpoint, requests):
            config = configuration(
                tmp_path,
                base_url=endpoint,
                sam3_checkpoint=str(checkpoint),
                services={
                    "vla": {
                        "adapter": "policy_rpc",
                        "settings": {"endpoint": f"http://127.0.0.1:{server.server_address[1]}"},
                    }
                },
                bindings={"vla": {"service": "vla", "operations": ["reset", "predict_actions"]}},
                policy={"role": "vla", "max_chunks": 2, "max_steps": 3},
                instructions="Pass an explicit prompt to pi0_pick.",
            )
            output = tmp_path / "episode"
            result = run_native(env, config, output, task="general_pickup")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    assert "Pass an explicit prompt to pi0_pick." in json.dumps(requests[0]["messages"])
    assert result["completed"] and result["steps"] == expected
    assert policy.resets == 3  # startup, delegation entry, delegation exit
    assert len(policy.inputs) == (expected + 1) // 2
    assert all(p["instruction"] == "Pick up the test object" for p in policy.inputs)
    rows = list(events(output, resolve=True))
    assert sum(r["event"] == "robot.transition" for r in rows) == expected
    delegation = next(
        r
        for r in rows
        if r["event"] == "call.started" and r["data"].get("operation") == "policy.delegate"
    )
    code = next(
        r
        for r in rows
        if r["event"] == "call.started" and r["operation_id"] == delegation["parent_operation_id"]
    )
    assert code["data"]["operation"] == "python"
    assert code["data"]["input_ref"] == calls[0][1]
    manifest = json.loads((output / "manifest.json").read_text())
    datasets = manifest["datasets"]["episode_000"]
    assert sum(s["frames"] for s in datasets["robot_instruction"]) == expected
    from acceptance_records import check_products

    check_products(
        output, method="pyrualean_policy", frames=expected, instruction_frames=expected, cameras=3
    )
    root = dataset_directory(output)
    instruction = json.loads(
        next((root / "robot_instruction").rglob("instruction.json")).read_text()
    )
    assert instruction["instruction"] == "Pick up the test object"
    assert instruction["instruction_source"] == "model_code"
    if limit > expected:
        assert "Pick up the test object" in json.dumps(requests[1]["messages"])
    # A runtime label alone is insufficient: reject unobserved/different code
    # and a detached execution receipt even when images/actions still exist.
    import copy

    from robouse_rsi.runtime.datasets.instructions import align_instructions
    from robouse_rsi.runtime.datasets.robot import training_frames, transitions

    frames, _ = training_frames(transitions(rows), rows)
    for damage in ("code", "response", "parent", "default_prompt"):
        changed = copy.deepcopy(rows)
        for row in changed:
            if (
                damage == "code"
                and row["event"] == "call.started"
                and row["operation_id"] == code["operation_id"]
            ):
                row["data"]["input_ref"]["code"] = "print('different code')"
            if damage == "response" and row["event"] == "response.received":
                row["event"] = "unobserved"
            if damage == "parent" and row["data"].get("operation") == "execute":
                row["parent_operation_id"] = None
            if damage == "default_prompt" and row["data"].get("operation") == "policy.delegate":
                row["data"]["instruction_source"] = "task_default"
        labelled, _, _ = align_instructions(frames, changed, {"status": "completed"})
        assert not labelled
