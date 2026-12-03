import ast
import json
import subprocess
import sys
import threading
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from robouse_rsi.config.execution.policies.action_dialogue import DialogueConfig
from robouse_rsi.execution.policies.icl.rollout import eval_one_episode
from robouse_rsi.execution.policies.service_rollout import run_episode
from robouse_rsi.integrations.registry import AdapterRegistry
from robouse_rsi.integrations.transport.http_rpc import HttpRpcClient, HttpRpcServer, RpcError
from robouse_rsi.integrations.transport.policy import PolicyClient, dispatch_for
from robouse_rsi.methods.robo_icl.policy import ICLAgent
from robouse_rsi.robotics.representations.conversion import convert_action_tensor
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec
from robouse_rsi.runtime.services.objects import ObjectAdapter

ROOT = Path(__file__).resolve().parents[1]


def test_no_framework_import_or_launch_in_active_sources():
    for directory in ("robouse_rsi", "environment"):
        for path in (ROOT / directory).rglob("*"):
            if path.suffix not in (".py", ".sh"):
                continue
            source = path.read_text()
            assert "third_party/RoboICL" not in source, path
            if path.suffix == ".py":
                for node in ast.walk(ast.parse(source)):
                    if isinstance(node, ast.ImportFrom):
                        assert not (node.module or "").startswith(("roboicl", "XPolicyLab")), path
                    if isinstance(node, ast.Import):
                        assert not any(
                            n.name.startswith(("roboicl", "XPolicyLab")) for n in node.names
                        ), path
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        assert not node.value.startswith(
                            ("roboicl.policy.", "roboicl.run", "roboicl.paths", "XPolicyLab.")
                        ), path
            assert "-m roboicl." not in source, path


def test_entrypoint_works_when_external_framework_is_unimportable():
    script = """
import sys
class Deny:
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in ('roboicl', 'XPolicyLab'):
            raise AssertionError('External framework imported: ' + fullname)
sys.meta_path.insert(0, Deny())
from robouse_rsi.methods.robo_icl.policy import ICLAgent
from robouse_rsi.runtime.launch import icl as icl_run
from robouse_rsi.execution.policies.icl import rollout as icl_rollout
from robouse_rsi.cli.commands.serve import icl as main
main(['--help'])
"""
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "--memory-strategy" in result.stdout


def test_policy_import_without_optional_demonstration_reader():
    script = """
import sys
sys.modules["h5py"] = None
from robouse_rsi.methods.robo_icl.policy import ICLAgent
"""
    subprocess.run([sys.executable, "-c", script], cwd=ROOT, check=True)


def state():
    return {
        f"{arm}_{field}": deepcopy(value)
        for arm in ("left", "right")
        for field, value in [
            ("ee_pose", [0.4, 0.1, 0.3, 1, 0, 0, 0]),
            ("ee_joint_state", [1.0]),
            ("arm_joint_state", [0.0] * 6),
        ]
    }


def test_delta_composition_and_action_norm_bounds():
    row = [0.004, 0, 0, 0, 0, 0.02, 1, 0, 0, 0, 0, 0, 0, 1]
    cfg = DialogueConfig(predict_horizon=2, execute_horizon=2)
    actions = convert_action_tensor([row, row], state(), cfg)
    np.testing.assert_allclose(actions[1]["left_ee_pose"][0], 0.408)
    np.testing.assert_allclose(
        actions[1]["left_ee_pose"][3:], [np.cos(0.02), 0, 0, np.sin(0.02)], atol=1e-7
    )
    invalid = row.copy()
    invalid[:3] = [0.02] * 3
    with pytest.raises(ValueError, match="norms"):
        convert_action_tensor([invalid], state(), cfg)
    for value in (True, float("nan"), float("inf")):
        invalid = row.copy()
        invalid[0] = value
        with pytest.raises(ValueError):
            convert_action_tensor([invalid], state(), cfg)


def test_actual_rollout_rpc_agent_memory_and_terminal_partial_chunk(tmp_path, monkeypatch):
    harness = tmp_path / "harness.json"
    harness.write_text(
        json.dumps(
            {
                "predict_horizon": 3,
                "execute_horizon": 3,
                "fixed_predict_horizon": True,
                "feedback_frames": 1,
            }
        )
    )
    monkeypatch.setenv("ASTRA_HARNESS_CONFIG", str(harness))
    monkeypatch.setenv("ASTRA_LOG_DIR", str(tmp_path / "agent"))
    from robouse_rsi.core.recording import record_evidence
    from robouse_rsi.runtime.recording import ExperimentRecorder

    output = tmp_path / "agent"
    recording = ExperimentRecorder(output, {"harness": json.loads(harness.read_text())})
    monkeypatch.setenv("ROBOUSE_RSI_RECORDING_ROOT", str(output))
    requests = []

    def generate(payload):
        requests.append(deepcopy(payload))
        response = {
            "output": [
                {
                    "type": "function_call",
                    "name": "act",
                    "call_id": str(len(requests)),
                    "arguments": json.dumps(
                        {
                            "actions": [[0.001, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1]] * 3,
                            "execution_note": "move",
                        }
                    ),
                }
            ],
            "usage": {"input_tokens": 10, "output_tokens": 20},
        }

        record_evidence("llm", "request.submitted", body=payload)
        record_evidence("llm", "response.received", body=response)
        return response

    registry = AdapterRegistry()
    registry.register("recorded", lambda spec: ObjectAdapter({"generate": generate}))

    class Environment:
        save_dir = tmp_path / "env"
        step_lim = 5
        current = state()
        step = 0

        def get_obs(self):
            return {
                "state": deepcopy(self.current),
                "instruction": "move",
                "additional_info": {"frequency": 25},
                "step": self.step,
                "vision": {
                    name: {"color": np.full((8, 8, 3), 17, dtype=np.uint8)}
                    for name in ("cam_head", "cam_left_wrist", "cam_right_wrist")
                },
            }

        def take_action(self, action):
            self.current.update(deepcopy(action))
            self.step += 1

        def is_episode_end(self):
            return self.step == self.step_lim

    with ServiceRuntime(
        {"model": ServiceSpec("recorded")},
        {"planner": RoleBinding("model", ("generate",))},
        registry,
    ) as services:
        services.recorder = recording.episode()
        agent = ICLAgent({"provider": "codex", "planner": services.role("planner")})
        server = HttpRpcServer(("127.0.0.1", 0), dispatch_for(agent))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        client = PolicyClient(f"http://127.0.0.1:{server.server_port}")
        try:
            assert HttpRpcClient(f"http://127.0.0.1:{server.server_port}").call("healthz")["ready"]
            with pytest.raises(RpcError):
                HttpRpcClient(f"http://127.0.0.1:{server.server_port}").call("__dict__")
            environment = Environment()
            run_episode(environment, client, eval_one_episode)
            assert environment.step == 5 and len(requests) == 2
            assert agent.live_memory.stats["captured_chunks"] == 2
            assert agent.live_memory.stats["omitted_chunks"] == 0
            from robouse_rsi.evaluation.records.experiments import events

            receipts = [
                r["data"]["record"]
                for r in events(tmp_path / "agent", resolve=True)
                if r["data"].get("source") == "tool_results.jsonl"
            ]
            assert [r["executed_steps"] for r in receipts] == [3, 2]
            assert receipts[-1]["terminal"] and receipts[-1]["unexecuted_steps"] == 1
            assert any(x.get("type") == "function_call_output" for x in requests[1]["input"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
            agent.close()

    from robouse_rsi.evaluation.runners.icl_replay import replay

    monkeypatch.delenv("ROBOUSE_RSI_RECORDING_ROOT")
    replay_result = replay(tmp_path / "agent", tmp_path / "replayed", strategy="full")
    assert replay_result["requests_matched"] == 2
    assert replay_result["actions_matched"] == 5
    assert replay_result["model_calls"] == 0

    recording.episode().finish("completed", verdict={"success": False})
    recording.finish("completed")
    recording.close()
    from acceptance_records import check_products

    check_products(output, method="roboicl", frames=5, llm_samples=2, cameras=3)
