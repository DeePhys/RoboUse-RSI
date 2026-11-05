"""Method presets must retain per-role dialogue and the common robot/UI format."""

import json
from pathlib import Path

import numpy as np
import pytest

from openrsi.analysis.live import LiveExperiments, llm_window
from openrsi.config.agent import validate_config
from openrsi.core.recording import record_evidence
from openrsi.core.services import BaseAdapter
from openrsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
from openrsi.integrations.benchmarks.protocol import BenchmarkSession
from openrsi.runtime.agent_run import execute_agent
from openrsi.runtime.services import ServiceRuntime, builtin_registry


class Scene:
    """Deterministic control fixture, never labelled as real simulation evidence."""

    identity = {"benchmark": "libero", "suite": "fixture", "task": 0, "seed": 0}
    max_steps = 10
    control_freq = 20
    instruction = "test movement"

    def reset(self):
        self.steps = 0
        self.terminated = self.truncated = False
        self.observation = {
            "agentview_image": np.zeros((32, 32, 3), dtype=np.uint8),
            "robot0_eye_in_hand_image": np.ones((32, 32, 3), dtype=np.uint8),
            "robot0_eef_pos": np.zeros(3),
            "robot0_eef_quat": np.array([0, 0, 0, 1]),
            "robot0_gripper_qpos": np.zeros(2),
            "robot0_joint_pos": np.zeros(7),
        }

    def step(self, action):
        self.steps += 1
        self.observation["robot0_eef_pos"][0] += action[0]

    def close(self):
        pass


def finish():
    return {"kind": "finish", "calls": [], "result": {"message": "bounded check"}, "note": ""}


def call(name, arguments):
    return {
        "kind": "call",
        "calls": [{"name": name, "arguments": arguments}],
        "result": None,
        "note": "one bounded step",
    }


@pytest.mark.parametrize("method", ["emerge", "embodied_evo"])
@pytest.mark.parametrize("terminal", [None, "success", "time_limit"])
def test_full_recording_and_live_view(method, terminal, tmp_path, monkeypatch):
    scene = Scene()
    if terminal:
        step = scene.step

        def terminal_step(action):
            step(action)
            scene.terminated = terminal == "success"
            scene.truncated = terminal == "time_limit"

        scene.step = terminal_step
    monkeypatch.setattr(
        "openrsi.integrations.benchmarks.loading.load_benchmark",
        lambda *a, **k: BenchmarkSession("libero", scene, StandardLiberoCodec()),
    )
    cfg = json.loads(Path(f"openrsi/config/{method}.example.json").read_text())
    cfg["recording"] = {"dataset_root": str(tmp_path / "datasets")}
    cfg["services"]["model"] = {"adapter": "test_model"}
    if method == "embodied_evo":
        cfg["code_session"].update(
            knowledge_root=str(tmp_path / "knowledge"), frozen_root=str(tmp_path / "frozen")
        )
    responses = [
        call("robot.execute_chunk", {"actions": [{"value": [0.1, 0, 0, 0, 0, 0, 0]}]}),
        finish(),
    ]
    if method == "embodied_evo":
        responses = [
            call("python.execute", {"code": "x=2; step({'value':[0.1,0,0,0,0,0,0]}); print(x)"}),
            call("knowledge.write", {"path": "lessons/new.md", "content": "fixture only"}),
            call("knowledge.freeze", {}),
            finish(),
        ]

    class Model(BaseAdapter):
        operations = frozenset({"generate"})

        def call(self, operation, payload, options, context):
            record_evidence("llm", "request.submitted", **payload)
            answer = (
                {"verdict": "unknown", "reason": "need more evidence"}
                if context.role == "verifier"
                else responses.pop(0)
            )
            record_evidence(
                "llm",
                "response.received",
                body={"raw_text": json.dumps(answer)},
                usage={"input_tokens": 10, "output_tokens": 5},
            )
            return answer

    registry = builtin_registry()
    registry.register("test_model", lambda spec: Model())
    definitions, bindings = validate_config(cfg)
    output = tmp_path / "run"
    with ServiceRuntime(definitions, bindings, registry) as services:
        report = execute_agent(cfg, services, output)
    assert report["benchmark"]["steps"] == 1
    assert report["benchmark"]["success"] is (terminal == "success")
    if terminal:
        assert report["agent"]["status"] == "environment_terminal"
        if method == "embodied_evo":
            code_record = next(
                (output / "episodes/episode_000/runtime").glob("*python_execute.json")
            )
            outcome = json.loads(code_record.read_text())["output"]
            assert outcome["status"] == "interrupted" and outcome["data"]["ok"]
            assert outcome["data"]["reason"] == "environment_terminal"
            assert not outcome["data"]["stderr"]
    result = json.loads((output / "episodes/episode_000/result.json").read_text())
    assert result["metrics"]["runtime_failed_calls"] == 0
    store = LiveExperiments(tmp_path)
    view = llm_window(store, "run")
    from openrsi.ui.conversations import conversations
    from openrsi.ui.presentation import EventPresentation

    items = conversations(view["events"], EventPresentation(output), view["execution"])["items"]
    roles = [item["role"] for item in items]
    expected_roles = (
        ["operator", "verifier", "operator"] if method == "emerge" else ["operator"] * 4
    )
    assert roles == (["operator"] if terminal else expected_roles)
    samples_path = next((tmp_path / "datasets").rglob("samples.json"))
    samples = json.loads(samples_path.read_text())
    assert len(samples) == len(roles)
    assert all(d["conversations"][-1]["from"] == "gpt" for d in samples)
    assert all(d["images"] for d in samples)
    records = [
        json.loads(p.read_text()) for p in (output / "episodes/episode_000/llm").glob("*.json")
    ]
    assert all(d["usage"]["input_tokens"] == 10 for d in records)
    assert store.media("run")
    assert list((tmp_path / "datasets").rglob("dataset_info.json"))
    assert list((tmp_path / "datasets").rglob("*.parquet"))
