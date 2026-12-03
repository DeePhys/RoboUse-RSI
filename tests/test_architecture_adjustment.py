import ast
import json
import sys
import threading
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from external_assets import asset_file


def test_action_spec_accepts_a_non_robodojo_robot():
    from robouse_rsi.robotics.motion.actions import ActionSpace, ActionSpec

    channels = (("arm", 3), ("gripper", 1))
    spec = ActionSpec(channels, ("x", "y", "z", "g"), np.zeros(4), np.ones(4), 17, "test robot")
    space = ActionSpace(spec.channels)
    decoded = space.decode([0.1, 0.2, 0.3, 0.4])
    assert space.encode(decoded.parameters) == pytest.approx([0.1, 0.2, 0.3, 0.4])
    with pytest.raises(ValueError, match="channels carry"):
        ActionSpec(channels, ("x",), np.zeros(1), np.ones(1), 17, "bad")


def test_code_dialogue_executes_and_replays_real_tool_feedback(tmp_path):
    from robouse_rsi.execution.code.dialogue.dialogue import run_openai_agent
    from robouse_rsi.execution.code.primitives.cells import ArmResult

    class Toolkit:
        finish = None
        turn_budget_exhausted = False
        robo = SimpleNamespace(_reported_success=lambda: False)

        def __init__(self):
            self.turns = []

        def get_tools_spec(self):
            return []

        def execute_tool(self, name, args):
            self.turns.append((name, args))
            if name == "finish":
                self.finish = {"done": True}
            return ArmResult({"stdout": "executed two controls", "executed_steps": 2})

    toolkit = Toolkit()
    requests = []

    def post(url, body, timeout):
        requests.append(deepcopy(body))
        if len(requests) == 1:
            return 503, "temporarily unavailable"
        name = "python" if len(requests) == 2 else "finish"
        return 200, {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"call-{len(requests)}",
                                "type": "function",
                                "function": {"name": name, "arguments": '{"code":"move()"}'},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 7, "completion_tokens": 2},
        }

    result = run_openai_agent(
        "Perform task",
        [],
        toolkit,
        model="fixture",
        base_url="http://localhost/v1",
        api_key=None,
        max_turns=3,
        budget_s=10,
        out_dir=tmp_path,
        transport=post,
        sleep=lambda _: None,
    )
    assert result["status"] == "completed" and result["requests"] == 3
    assert result["total_tokens"] == 18 and not result["errors"]
    assert [name for name, _ in toolkit.turns] == ["python", "finish"]
    history = requests[2]["messages"]
    assert [m["role"] for m in history] == ["user", "assistant", "tool"]
    assert history[-1]["tool_call_id"] == history[-2]["tool_calls"][0]["id"]
    assert json.loads(history[-1]["content"])["executed_steps"] == 2


@pytest.mark.parametrize(
    "mode,expected", [("timeout", "timeout"), ("malformed", "malformed"), ("nudge", "completed")]
)
def test_code_dialogue_flow_does_not_own_transport(mode, expected):
    from robouse_rsi.orchestration.workflows.code_dialogue import CodeDialogueWorkflow

    calls = []
    nudges = []
    warnings = []
    context = SimpleNamespace(
        remaining=lambda: 0 if mode == "timeout" else 10,
        over=lambda: False,
        budget_exhausted=lambda: False,
        finished=lambda: False,
        ask=lambda: calls.append("ask") or {},
        remember=lambda response: ["invalid"] if mode == "malformed" else [],
        execute=lambda calls: 1,
        terminal=lambda: False,
        nudge=nudges.append,
        warn=warnings.append,
    )
    assert CodeDialogueWorkflow(nudges=1, max_malformed_streak=1).run(context) == expected
    assert len(calls) == (0 if mode == "timeout" else 2)
    assert len(nudges) == (1 if mode == "nudge" else 0)
    assert bool(warnings) == (mode == "malformed")


def test_shutdown_timeout_preserves_active_resource_then_closes_on_owner_thread():
    from robouse_rsi.core.services import BaseAdapter, RoleBinding, ServiceSpec
    from robouse_rsi.integrations.registry import AdapterRegistry
    from robouse_rsi.runtime.services import ServiceRuntime

    entered, release = threading.Event(), threading.Event()
    contexts, closed = [], []

    class Adapter(BaseAdapter):
        operations = frozenset({"work"})

        def call(self, operation, payload, options, context):
            contexts.append(context)
            entered.set()
            assert release.wait(5)

        def close(self):
            closed.append(threading.get_ident())

    registry = AdapterRegistry()
    registry.register("test", lambda spec: Adapter())
    runtime = ServiceRuntime(
        {"a": ServiceSpec("test")}, {"role": RoleBinding("a", ("work",))}, registry
    )
    thread = threading.Thread(target=runtime.role("role").call)
    thread.start()
    try:
        assert entered.wait(2)
        with pytest.raises(TimeoutError, match="shutdown timed out"):
            runtime.close(timeout=0.01)
        assert not closed and contexts[0].cancel.is_set()
        with pytest.raises(RuntimeError, match="closed"):
            runtime.role("role").call()
    finally:
        release.set()
        thread.join(2)
        runtime.close(timeout=2)
    assert closed == [threading.get_ident()]


def test_generic_agent_can_use_workspace_knowledge(tmp_path):
    from robouse_rsi.config.orchestration.agent import validate_config
    from robouse_rsi.context.knowledge.publication import CampaignKnowledge

    config = json.loads(asset_file("robouse_rsi/config/embodied_evo.example.json").read_text())
    config["method"] = {"name": "agent"}
    store = CampaignKnowledge(tmp_path / "knowledge", {"learned": "skills_lessons"})
    store.bind(
        config, "custom_executor", {"name": "learned", "access": "write"}, tmp_path / "trial"
    )
    validate_config(config)
    assert config["code_session"]["publication"] == "external"
    assert "knowledge.freeze" not in config["agent"]["policy"]["allowed_tools"]


def test_custom_workflow_can_configure_verification(tmp_path):
    from robouse_rsi.config.orchestration.agent import validate_config
    from robouse_rsi.orchestration.assembly.agent import assemble
    from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry

    config = json.loads(asset_file("robouse_rsi/config/emerge.example.json").read_text())
    config["verification"] = config.pop("emerge")
    config["method"] = {"name": "user_workflow"}
    definitions, bindings = validate_config(config)
    workflow = SimpleNamespace(context_kind="agent", configure_verification=Mock())
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        _, runner = assemble(config, services, tmp_path, workflow=workflow)
    assert runner.workflow is workflow
    workflow.configure_verification.assert_called_once()


def test_atomic_write_failure_keeps_previous_document(tmp_path):
    from robouse_rsi.utils.io.json import atomic_json

    destination = tmp_path / "nested/result.json"
    atomic_json(destination, {"text": "正常"}, durable=True)
    with pytest.raises(ValueError):
        atomic_json(destination, {"invalid": float("nan")})
    assert json.loads(destination.read_text()) == {"text": "正常"}
    assert list(destination.parent.iterdir()) == [destination]


def test_libero_frequency_is_passed_to_native_constructor(monkeypatch, tmp_path):
    from robouse_rsi.integrations.benchmarks.libero import LiberoEnvironment

    native = Mock(return_value=SimpleNamespace(env=SimpleNamespace(close=lambda: None)))
    benchmark = SimpleNamespace(
        get_benchmark=lambda suite: (
            lambda: SimpleNamespace(
                n_tasks=1,
                get_task_init_states=lambda task: [0],
            )
        )
    )
    monkeypatch.setitem(
        sys.modules, "omegaconf", SimpleNamespace(OmegaConf=SimpleNamespace(create=lambda cfg: cfg))
    )
    monkeypatch.setitem(
        sys.modules, "rlinf.envs.sim.libero.libero_env", SimpleNamespace(LiberoEnv=native)
    )
    monkeypatch.setitem(
        sys.modules, "rlinf.envs.sim.libero.utils", SimpleNamespace(benchmark=benchmark)
    )
    for name in ("LIBERO_TYPE", "MUJOCO_GL", "PYOPENGL_PLATFORM", "LIBERO_CONFIG_PATH"):
        monkeypatch.setenv(name, "fixture")
    env = LiberoEnvironment(task=0, control_freq=17, config_root=tmp_path)
    assert native.call_args.kwargs["cfg"]["init_params"]["control_freq"] == env.control_freq == 17
    env.close()


def test_sublayer_boundaries_include_relative_imports():
    from test_architecture import PACKAGE, resolved_imports

    paths = [
        *(PACKAGE / "robotics/perception").rglob("*.py"),
        *(PACKAGE / "orchestration/workflows").rglob("*.py"),
        PACKAGE / "utils/io/json.py",
        PACKAGE / "utils/redaction.py",
    ]
    for path in paths:
        relative = path.relative_to(PACKAGE)
        for node in ast.walk(ast.parse(path.read_text())):
            for name in resolved_imports(node, relative):
                if relative.parts[:2] == ("robotics", "perception"):
                    assert not name.startswith("robouse_rsi.execution.tools"), (relative, name)
                if relative.parts[:2] == ("orchestration", "workflows"):
                    assert name.split(".")[0] not in {
                        "threading",
                        "subprocess",
                        "requests",
                        "urllib",
                        "socket",
                    }, (relative, name)
    node = ast.parse("from ... import runtime").body[0]
    assert "robouse_rsi.runtime" in resolved_imports(node, Path("robotics/perception/example.py"))


def test_unsupported_training_archive_is_rejected_without_rewriting(tmp_path, monkeypatch):
    from robouse_rsi.runtime.datasets.recording import _finalize_local

    monkeypatch.setattr("robouse_rsi.runtime.datasets.recording.skip_export", lambda root: False)
    path = tmp_path / "manifest.json"
    content = {
        "recording": {"primary": "dual-v1"},
        "datasets": {"episode_000": {"llm_format": "old", "robot": []}},
    }
    path.write_text(json.dumps(content))
    before = path.read_bytes()
    with pytest.raises(ValueError, match="unsupported training format"):
        _finalize_local(tmp_path)
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_campaign_knowledge_provider_is_injected_without_new_content_store(tmp_path):
    from robouse_rsi.context.knowledge.publication import CampaignKnowledge

    events = []

    class Provider:
        def __init__(self, root):
            self.root = root

        def bind(self, config, executor, access, trial, snapshot):
            events.append(("bind", access, snapshot))
            config["knowledge_path"] = str(self.root)

        def freeze(self):
            events.append(("freeze",))
            return {"sha256": "fixture-digest", "files": ["lesson.md"]}

        def verify(self, snapshot):
            events.append(("verify", snapshot["sha256"]))

    store = CampaignKnowledge(tmp_path, {"learned": "custom"}, providers={"custom": Provider})
    store.bind({}, "custom_executor", {"name": "learned", "access": "write"}, tmp_path / "trial")
    snapshot = store.freeze("learned")
    store.bind({}, "custom_executor", {"name": "learned", "access": "read"}, tmp_path / "test")
    store.verify("learned")
    assert snapshot["protocol"] == "custom"
    assert events == [
        ("bind", "write", None),
        ("freeze",),
        ("bind", "read", {"sha256": "fixture-digest", "files": ["lesson.md"]}),
        ("verify", "fixture-digest"),
    ]
