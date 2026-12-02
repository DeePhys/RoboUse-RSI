"""Method presets must retain per-role dialogue and the common robot/UI format."""

import json

import numpy as np
import pytest
from external_assets import asset_file

from robouse_rsi.config.agent import validate_config
from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.evaluation.records.live import LiveExperiments, llm_window
from robouse_rsi.integrations.benchmarks.libero_standard import StandardLiberoCodec
from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession
from robouse_rsi.runtime.launch.agent import execute_agent
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry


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
        "robouse_rsi.integrations.benchmarks.service.load_benchmark",
        lambda *a, **k: BenchmarkSession("libero", scene, StandardLiberoCodec()),
    )
    cfg = json.loads(asset_file(f"robouse_rsi/config/{method}.example.json").read_text())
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
    from robouse_rsi.ui.views.conversations import conversations
    from robouse_rsi.ui.views.presentation import EventPresentation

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
    if terminal is None:
        from acceptance_records import check_products

        check_products(output, method=method, frames=1, cameras=2)


@pytest.mark.parametrize(
    "method", ["emerge", "harness_vla", "harness_vla_native", "harness_default"]
)
def test_emerge_delegates_subgoal_verifies_and_recovers_with_policy(tmp_path, monkeypatch, method):
    from robouse_rsi.evaluation.records.experiments import events

    scene = Scene()
    monkeypatch.setattr(
        "robouse_rsi.integrations.benchmarks.service.load_benchmark",
        lambda *a, **k: BenchmarkSession("libero", scene, StandardLiberoCodec()),
    )
    cfg = json.loads(asset_file("robouse_rsi/config/emerge.example.json").read_text())
    cfg.pop("actions")
    cfg["agent"]["policy"]["allowed_tools"] = ["policy.run"]
    cfg["services"]["model"] = {"adapter": "test_model"}
    cfg["services"]["policy"] = {"adapter": "test_policy"}
    cfg["bindings"]["vla"] = {"service": "policy", "operations": ["reset", "predict_actions"]}
    cfg["policies"] = {"pi05": {"role": "vla", "replan_steps": 1}}
    cfg["recording"] = {"dataset_root": str(tmp_path / "datasets")}
    responses = [
        call(
            "policy.run", {"policy": "pi05", "instruction": "Approach the object", "max_steps": 2}
        ),
        call(
            "policy.run", {"policy": "pi05", "instruction": "Move closer and grasp", "max_steps": 2}
        ),
        finish(),
    ]
    if method.startswith("harness"):
        cfg["method"] = {"name": "agent"}
        cfg.pop("verification", None)
        cfg.pop("emerge", None)
        cfg["agent"]["policy"]["allowed_tools"] = ["pi0_pick"]
        cfg["skills"] = [{"name": "pi0_pick", "policy": "pi05", "max_steps": 2, "max_chunks": 2}]
        for response in responses[:-1]:
            args = response["calls"][0]["arguments"]
            response["calls"] = [
                {"name": "pi0_pick", "arguments": {"prompt": args["instruction"], "max_chunks": 2}}
            ]
    native = method == "harness_vla_native"
    if native:
        cfg["agent"]["kind"] = "native_tools"
        cfg["bindings"]["operator"] = {"service": "model", "operations": ["next", "finish"]}
    if method == "harness_default":
        for response in responses[:-1]:
            response["calls"][0]["arguments"].pop("prompt")
    verifications = []
    inputs = []
    resets = []

    class Model(BaseAdapter):
        operations = frozenset({"generate", "next", "finish"})

        def call(self, operation, payload, options, context):
            if operation == "finish":
                return None
            if native:
                # Native sessions submit a wire request and return a parsed tool receipt.
                # The initial request may be text-only; camera tools add images later.
                record_evidence(
                    "llm",
                    "request.submitted",
                    body={"messages": [{"role": "user", "content": json.dumps(payload)}]},
                )
            else:
                record_evidence("llm", "request.submitted", **payload)
            if context.role == "verifier":
                verifications.append(scene.steps)
                answer = {
                    "verdict": "failed" if len(verifications) == 1 else "passed",
                    "reason": "fixture observation",
                }
            else:
                answer = responses.pop(0)
            if native and answer["kind"] == "call":
                answer = {"kind": "call", "id": f"native-{scene.steps}", **answer["calls"][0]}
                record_evidence(
                    "llm",
                    "response.received",
                    body={
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "id": answer["id"],
                                            "type": "function",
                                            "function": {
                                                "name": answer["name"],
                                                "arguments": json.dumps(answer["arguments"]),
                                            },
                                        }
                                    ],
                                }
                            }
                        ]
                    },
                )
            else:
                record_evidence("llm", "response.received", body={"raw_text": json.dumps(answer)})
            return answer

    class Policy(BaseAdapter):
        operations = frozenset({"reset", "predict_actions"})

        def call(self, operation, payload, options, context):
            if operation == "reset":
                resets.append(scene.steps)
                return None
            inputs.append(payload)
            return [{"value": [0.01, 0, 0, 0, 0, 0, 0]}] * 3

    registry = builtin_registry()
    registry.register("test_model", lambda spec: Model())
    registry.register("test_policy", lambda spec: Policy())
    definitions, bindings = validate_config(cfg)
    output = tmp_path / "run"
    with ServiceRuntime(definitions, bindings, registry) as services:
        report = execute_agent(cfg, services, output)
    assert report["benchmark"]["steps"] == 4
    assert verifications == ([2, 4] if method == "emerge" else [])
    assert resets == [0, 2, 2, 4]
    assert [p["step"] for p in inputs] == [0, 1, 2, 3]
    expected_instructions = ["Approach the object"] * 2 + ["Move closer and grasp"] * 2
    if method == "harness_default":
        expected_instructions = [scene.instruction] * 4
    assert [p["instruction"] for p in inputs] == expected_instructions
    rows = list(events(output, resolve=True))
    assert sum(r["event"] == "robot.transition" for r in rows) == 4
    manifest = json.loads((output / "manifest.json").read_text())
    instruction_frames = 0 if method == "harness_default" else 4
    assert (
        sum(s["frames"] for s in manifest["datasets"]["episode_000"]["robot_instruction"])
        == instruction_frames
    )

    if method.startswith("harness") and method != "harness_default":
        import copy

        from robouse_rsi.runtime.datasets.instructions import align_instructions
        from robouse_rsi.runtime.datasets.robot import training_frames, transitions

        frames, _ = training_frames(transitions(rows), rows)
        for damage in ("arguments", "response", "prediction", "parent"):
            changed = copy.deepcopy(rows)
            for row in changed:
                operation = row["data"].get("operation")
                if (
                    damage == "arguments"
                    and operation == "pi0_pick"
                    and row["event"] == "call.started"
                ):
                    row["data"]["input_ref"]["prompt"] = "unobserved instruction"
                if damage == "response" and row["event"] == "response.received":
                    row["event"] = "unobserved"
                if (
                    damage == "prediction"
                    and operation == "predict_actions"
                    and row["event"] == "call.started"
                ):
                    row["data"]["input_ref"]["instruction"] = "different policy input"
                if damage == "parent" and operation == "execute":
                    row["parent_operation_id"] = None
            labelled, _, _ = align_instructions(frames, changed, {})
            assert not labelled, damage

    from acceptance_records import check_products

    check_products(
        output,
        method=method,
        frames=4,
        instruction_frames=instruction_frames,
        cameras=2,
        llm_images=not native,
    )
