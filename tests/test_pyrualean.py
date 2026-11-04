"""Real upstream cells and process transport, with explicit model/physics/SAM3 test doubles."""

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

from openrsi.config.pyrualean import PyRUALeanConfig
from openrsi.integrations.pyrualean.observations import (
    ACTION,
    CAMERAS,
    joint_action,
    public_observation,
)
from openrsi.integrations.pyrualean.protocol import MAX_MESSAGE, receive, send
from openrsi.integrations.pyrualean.source import COMMIT, activate, verify_source
from openrsi.methods.registry import builtin_methods

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "third_party/PyRUA-Lean"


@pytest.fixture
def upstream():
    if not (SOURCE / "src/pyrualean/play.py").is_file():
        pytest.skip("Initialize the optional PyRUA-Lean submodule")
    for name in ("mcp", "httpx", "uvicorn", "PIL", "scipy"):
        pytest.importorskip(name)
    activate(SOURCE)


def test_method_context_and_action_order():
    method = builtin_methods().build({"name": "pyrualean"}, context_kind="native_policy")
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
        builtin_methods().build({"name": "pyrualean"}, context_kind="shell")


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
    ],
)
def test_invalid_config(settings):
    with pytest.raises(ValueError):
        PyRUALeanConfig(**settings)


def test_config_relative_paths_and_no_embedded_credentials(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"source_root": "source", "policy_python": "bin/python"}))
    config = PyRUALeanConfig.load(path)
    assert config.source_root == tmp_path / "source"
    assert config.policy_python == tmp_path / "bin/python"
    path.write_text('{"api_key": "test-value"}')
    with pytest.raises(ValueError, match="Unknown"):
        PyRUALeanConfig.load(path)


def test_frozen_source_and_drift(upstream, monkeypatch):
    import openrsi.integrations.pyrualean.source as source

    assert verify_source(SOURCE)["commit"] == COMMIT
    original = source.subprocess.check_output
    monkeypatch.setattr(
        source.subprocess,
        "check_output",
        lambda command, **kw: (
            " M src/pyrualean/arms.py" if "status" in command else original(command, **kw)
        ),
    )
    with pytest.raises(ValueError, match="clean and pinned"):
        activate(SOURCE)


class FakeEnv:
    """Joint-target test environment; does not simulate manipulation or grant task success."""

    def __init__(self, limit=50):
        self.take_action_cnt, self.env_seeds = [0], [3]
        self.step_lim, self.eval_seed = limit, 2
        self.success = [True]
        self.state = {key: np.zeros(size) for key, size in ACTION.items()}
        self.state.update(left_ee_joint_state=np.ones(1), right_ee_joint_state=np.ones(1))
        self.reward_manager = SimpleNamespace(get_reward=lambda final_check: [0.0])
        self.setup = []
        self.eval_one_episode = lambda: None

    def get_obs(self):
        from pyrualean.hosts import robodojo_kinematics as kin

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
    assert obs["additional_info"] == {"pyrualean": {"step": 0}}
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
                "source_root": str(SOURCE),
                "policy_python": sys.executable,
                "max_wall_seconds": 30,
                "wrap_up_seconds": 5,
                **settings,
            }
        )
    )
    return path


def test_real_worker_capture_has_no_actions_or_score(upstream, tmp_path):
    from openrsi.runtime.pyrualean import run

    env, output = FakeEnv(), tmp_path / "capture"
    result = run(env, configuration(tmp_path), output, task="fold_clothes", capture_only=True)
    assert result["completed"] and not result["scored"] and result["success"] is None
    assert result["steps"] == 0 and result["actions"] == 0
    assert not (output / "actions.jsonl").exists()
    assert (output / "upstream/card/cam_head.png").is_file()
    prompt = (output / "upstream/prompt.txt").read_text()
    assert "robo" in prompt and "Test the public robot interface." in prompt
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
    import openrsi.runtime.pyrualean as runtime

    original = runtime.owned_process
    bootstrap = """
import sys
from openrsi.config.pyrualean import PyRUALeanConfig
from openrsi.integrations.pyrualean.source import activate
activate(PyRUALeanConfig.load(sys.argv[sys.argv.index('--config')+1]).source_root)
from pyrualean.hosts import sam3_local
import numpy as np
class FakeSam3:
    def segment(self, image, **kwargs):
        mask = np.zeros(image.shape[:2], dtype=bool)
        mask[10:20, 20:30] = True
        return sam3_local.Segmented(True, score=1.0, box=[20,10,30,20], mask=mask)
sam3_local.shared = lambda **kwargs: FakeSam3()
from openrsi.cli.pyrualean_commands import worker
raise SystemExit(worker(sys.argv[1:]))
"""

    @contextmanager
    def process(command, **kwargs):
        assert command[2:5] == ["-m", "openrsi.cli.main", "pyrualean-worker"]
        with original([command[0], "-u", "-c", bootstrap, *command[5:]], **kwargs) as proc:
            yield proc

    monkeypatch.setattr(runtime, "owned_process", process)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")


def test_full_upstream_cells_http_motion_and_native_reporting(fake_sam3_worker, tmp_path):
    from openrsi.runtime.pyrualean import run_native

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
    actions = [json.loads(row) for row in (output / "actions.jsonl").read_text().splitlines()]
    assert 2 < len(actions) == result["steps"] <= 50
    assert [a["step_after"] for a in actions] == list(range(1, result["steps"] + 1))
    assert all(set(a["action"]) == set(ACTION) for a in actions)
    assert all(a["action"]["right_arm_joint_state"] == [0] * 6 for a in actions)
    turns = json.loads((output / "upstream/tool_turns.json").read_text())
    assert len(turns) == 4
    assert "AssertionError" not in json.dumps(turns)
    assert any(abs(v) > 0.01 for a in actions for v in a["action"]["left_arm_joint_state"])
    assert len(requests) == 4
    assert {x["function"]["name"] for x in requests[0]["tools"]} == {"python", "finish"}
    assert requests[0]["reasoning_effort"] == "high"
    assert requests[0]["max_tokens"] == 8192
    policy = json.loads((output / "policy-result.json").read_text())
    assert policy["generation"]["input_tokens"] == 40
    assert policy["env_steps_total"] == result["steps"]
    dependencies = json.loads((output / "upstream/dependencies.json").read_text())
    assert dependencies["sam3_checkpoint"]["bytes"] == 0  # explicit test double
    assert len(dependencies["sam3_checkpoint"]["sha256"]) == 64


def test_provider_failure_is_unscored_with_no_native_report(fake_sam3_worker, tmp_path):
    from openrsi.runtime.pyrualean import run_native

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
    assert not result["completed"] and not result["scored"] and result["success"] is None
    assert result["steps"] == 0
    assert not (env.save_dir / "_result.json").exists()
    assert json.loads((output / "policy-result.json").read_text())["status"] == "planner_error"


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
    from openrsi.runtime.pyrualean import run_native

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
    assert (
        json.loads((output / "policy-result.json").read_text())["env_steps_total"] == expected_steps
    )


def test_noncooperative_cell_is_bounded_and_worker_reaped(fake_sam3_worker, tmp_path):
    from openrsi.runtime.pyrualean import run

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
    from openrsi.runtime.pyrualean import PyRUALeanContext

    context = PyRUALeanContext(FakeEnv(), configuration(tmp_path), tmp_path, "fold_clothes")
    action = {key: [0] * size for key, size in ACTION.items()}
    context.pending = action
    context.call = lambda *args, **kwargs: None
    context.execute(action)
    with pytest.raises(ValueError, match="unexecuted"):
        context.execute(action)
    assert context.step == 1


def test_deadline_prevents_dispatch(upstream, tmp_path):
    from openrsi.runtime.pyrualean import PyRUALeanContext

    context = PyRUALeanContext(FakeEnv(), configuration(tmp_path), tmp_path, "fold_clothes")
    context.deadline = time.monotonic() - 1
    with pytest.raises(TimeoutError):
        context.call("action")
    assert context.step == 0


def test_cli_dry_run_uses_requested_seed_variant_and_joint_workflow(upstream, capsys):
    from openrsi.cli.main import main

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
