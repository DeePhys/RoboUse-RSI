import json
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import pytest
from external_assets import asset_file

from robouse_rsi.config.runtime.services import parse_services
from robouse_rsi.context.assembly.strategies import ICLContextStrategy
from robouse_rsi.context.memory.episode import InteractionMemory
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.core.types import (
    Action,
    ActionChunk,
    EpisodeResult,
    ExecutionReceipt,
    MonitorResult,
    Observation,
)
from robouse_rsi.integrations.models.http import LocalPi05Adapter
from robouse_rsi.integrations.providers.judge_contracts import SessionInput
from robouse_rsi.integrations.registry import AdapterRegistry
from robouse_rsi.runtime.runners.episode import EpisodeRunner
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry
from robouse_rsi.runtime.services.assembly import build_services
from robouse_rsi.runtime.services.objects import EnvironmentAdapter, ObjectAdapter
from robouse_rsi.runtime.services.roles import ServiceMonitor


class Recorder(BaseAdapter):
    operations = frozenset({"generate"})

    def __init__(self):
        self.starts = self.closes = 0
        self.calls = []

    def start(self):
        self.starts += 1

    def close(self):
        self.closes += 1

    def call(self, operation, payload, options, context):
        self.calls.append((payload, options, context))
        return payload


def shared(adapter):
    registry = AdapterRegistry()
    registry.register("test", lambda spec: adapter)
    return ServiceRuntime(
        {"model": ServiceSpec("test")},
        {
            "planner": RoleBinding("model", ("generate",), {"temperature": 0.4}),
            "monitor": RoleBinding("model", ("generate",), {"temperature": 0}),
        },
        registry,
    )


def test_shared_instance_independent_profiles_sessions_and_lifecycle():
    adapter = Recorder()
    runtime = shared(adapter)
    assert adapter.starts == 0
    with runtime:
        planner = runtime.role("planner")
        monitor = runtime.role("monitor")
        planner.call("plan")
        monitor.call("check")
        planner.call("again", temperature=0.8)
        assert adapter.starts == 1
        assert adapter.calls[0][2].session == adapter.calls[2][2].session
        assert adapter.calls[0][2].session != adapter.calls[1][2].session
        assert [call[1]["temperature"] for call in adapter.calls] == [0.4, 0, 0.8]
        assert len({call[2].request_id for call in adapter.calls}) == 3
        assert runtime.describe()["planner"]["service"] == "model"
    runtime.close()
    assert adapter.closes == 1
    with pytest.raises(RuntimeError, match="closed"):
        planner.call("late")


def test_unknown_capabilities_rejected_before_start():
    recorder = Recorder()
    registry = AdapterRegistry()
    registry.register("test", lambda spec: recorder)
    with pytest.raises(ValueError, match="unsupported"):
        ServiceRuntime(
            {"m": ServiceSpec("test")}, {"vla": RoleBinding("m", ("predict_actions",))}, registry
        )
    assert recorder.starts == 0


def test_failed_start_cleans_up_and_does_not_claim_environment():
    recorder = Recorder()
    recorder.exclusive = True
    recorder.ready = Mock(side_effect=[False, True])
    runtime = shared(recorder)
    with pytest.raises(RuntimeError, match="not ready"):
        runtime.role("planner").call("fail")
    runtime.role("monitor").call("retry")
    runtime.close()
    assert recorder.closes == 2


def test_environment_single_writer_and_read_observer():
    adapter = ObjectAdapter(
        {"execute": lambda x: x, "observe": lambda _: Observation("task", 4)},
        exclusive=True,
        read_operations={"observe"},
    )
    registry = AdapterRegistry()
    registry.register("env", lambda spec: adapter)
    with ServiceRuntime(
        {"sim": ServiceSpec("env")},
        {
            "environment": RoleBinding("sim", ("execute", "observe")),
            "observer": RoleBinding("sim", ("observe",)),
        },
        registry,
    ) as runtime:
        owner = runtime.role("environment")
        owner.call("action", operation="execute")
        assert runtime.role("observer").call().step == 4
        with pytest.raises(RuntimeError, match="execution session"):
            runtime.role("environment").call("other action", operation="execute")
        with pytest.raises(ValueError, match="cannot call"):
            runtime.role("observer").call(operation="execute")


def test_judge_continuations_do_not_cross_roles_or_sessions(tmp_path):
    specs = {"model": ServiceSpec("judge", {"engine": "api", "model": "test-model"})}
    bindings = {role: RoleBinding("model", ("generate",)) for role in ("planner", "monitor")}
    contexts = []

    def complete(client, context, **kwargs):
        contexts.append(context)
        return {"session_id": f"id{len(contexts)}", "result": "ok"}

    with patch("robouse_rsi.integrations.providers.llm_client.LLMClient.complete", complete):
        with ServiceRuntime(specs, bindings, builtin_registry()) as runtime:
            planner = runtime.role("planner")
            monitor = runtime.role("monitor")
            for role in [planner, monitor, planner, runtime.role("planner")]:
                role.call(
                    SessionInput("prompt"), output=tmp_path / "result.json", continue_session=True
                )
    assert [c.session_id for c in contexts] == [None, None, "id1", None]


def test_chat_transport_credentials_and_role_profiles(monkeypatch):
    monkeypatch.setenv("TEST_SERVICE_KEY", "dummy-key")
    specs = {
        "model": ServiceSpec(
            "chat_http",
            {
                "endpoint": "http://localhost:8301/v1",
                "model": "local",
                "api_key_env": "TEST_SERVICE_KEY",
            },
        )
    }
    with patch("requests.post") as post:
        post.return_value.json.return_value = {"choices": []}
        with ServiceRuntime(
            specs,
            {"planner": RoleBinding("model", ("generate",), {"temperature": 0.3})},
            builtin_registry(),
        ) as runtime:
            runtime.role("planner").call([{"role": "user", "content": "hi"}])
            assert "dummy-key" not in repr(runtime.describe())
    assert post.call_args.args == ("http://localhost:8301/v1/chat/completions",)
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer dummy-key"
    assert post.call_args.kwargs["json"]["temperature"] == 0.3


def test_missing_key_fails_before_network(monkeypatch):
    monkeypatch.delenv("MISSING_SERVICE_KEY", raising=False)
    with patch("requests.post") as post:
        with ServiceRuntime(
            {
                "m": ServiceSpec(
                    "chat_http",
                    {
                        "endpoint": "http://localhost",
                        "model": "x",
                        "api_key_env": "MISSING_SERVICE_KEY",
                    },
                )
            },
            {"planner": RoleBinding("m", ("generate",))},
            builtin_registry(),
        ) as runtime:
            with pytest.raises(ValueError, match="credential"):
                runtime.role("planner").call([])
        post.assert_not_called()


def test_real_http_rpc_roundtrip_and_no_remote_shutdown():
    from robouse_rsi.integrations.transport.http_rpc import HttpRpcServer

    received = []

    def dispatch(method, args, kwargs):
        received.append(method)
        return {"status": "ok"} if method == "healthz" else kwargs

    server = HttpRpcServer(("127.0.0.1", 0), dispatch)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        port = server.server_address[1]
        with ServiceRuntime(
            {
                "sim": ServiceSpec(
                    "http_rpc",
                    {
                        "endpoint": f"http://127.0.0.1:{port}",
                        "methods": ["read_state"],
                        "read_operations": ["read_state"],
                    },
                )
            },
            {"observer": RoleBinding("sim", ("read_state",))},
            builtin_registry(),
        ) as runtime:
            assert runtime.role("observer").call({"step": 12}) == {"step": 12}
        assert received == ["healthz", "read_state"]
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_episode_runner_through_services_keeps_memory_and_monitor():
    class Env:
        step = 0

        def reset(self):
            self.step = 0

        def get_obs(self):
            return Observation("move", self.step)

    class Codec:
        def reset(self, environment, **options):
            environment.reset(**options)

        def observe(self, environment):
            return self.observation(environment.get_obs())

        def observation(self, raw):
            return raw

        def execute(self, env, action):
            env.step += 1
            return ExecutionReceipt(1, 1, "completed", final_step=env.step)

        def episode_done(self, env):
            return env.step == 2

        def result(self, env):
            return EpisodeResult(True, env.step, "success")

        def action_schema(self, env):
            return {"type": "delta"}

    from robouse_rsi.evaluation.detection.pipeline import MonitorPipeline

    env = Env()
    contexts = []
    action = ActionChunk((Action("arm", "move"),))

    def decide(context):
        contexts.append(context)
        return action

    registry = AdapterRegistry()
    registry.register("env", lambda spec: EnvironmentAdapter(env, Codec()))
    registry.register(
        "model",
        lambda spec: ObjectAdapter(
            {
                "generate": lambda payload: (
                    decide(payload) if hasattr(payload, "trajectory") else MonitorResult()
                )
            }
        ),
    )
    with ServiceRuntime(
        {"sim": ServiceSpec("env"), "model": ServiceSpec("model")},
        {
            "environment": RoleBinding(
                "sim", ("reset", "observe", "execute", "episode_done", "result", "action_schema")
            ),
            "planner": RoleBinding("model", ("generate",)),
            "monitor": RoleBinding("model", ("generate",)),
        },
        registry,
    ) as services:
        memory = InteractionMemory()
        runner = EpisodeRunner.from_services(
            services=services,
            context=ICLContextStrategy(),
            memory=memory,
            monitor=MonitorPipeline("passive", (ServiceMonitor(services.role("monitor")),)),
        )
        result = runner.run()
        assert result.success and result.steps == 2
        assert len(memory.units()) == 2
        assert len(contexts) == 2 and contexts[1].trajectory
        assert memory.records()[0].monitor_events


def test_vlm_uses_service_and_retains_json_retry():
    from robouse_rsi.context.assembly.diagnosis import VlmDiagnosisInput
    from robouse_rsi.evaluation.detection.vlm import call_vlm

    def response(text):
        return {"choices": [{"message": {"content": text}}]}

    role = Mock()
    role.call.side_effect = [
        response("not JSON"),
        response(
            json.dumps(
                {"failure_type": "missed", "object_in_gripper": False, "correction": "regrasp"}
            )
        ),
    ]
    result = call_vlm(VlmDiagnosisInput("task", True, (), (), {}), service=role)
    assert result["attempts"] == 2 and not result["parse_error"]
    assert len(role.call.call_args_list[1].args[0]) == 3


def test_local_pi05_failed_start_reaps_owned_child(tmp_path):
    python = tmp_path / "python"
    python.touch()
    weights = tmp_path / "weights"
    weights.mkdir()
    adapter = LocalPi05Adapter(
        ServiceSpec(
            "local_pi05",
            {
                "python": str(python),
                "weights": str(weights),
                "port": 8877,
                "log": str(tmp_path / "server.log"),
            },
        )
    )
    registry = AdapterRegistry()
    registry.register("owned", lambda spec: adapter)
    process = Mock()
    process.poll.return_value = None
    with (
        patch("socket.socket"),
        patch("subprocess.Popen", return_value=process) as spawn,
        patch.object(adapter, "ready", side_effect=ValueError("bad health")),
    ):
        with ServiceRuntime(
            {"v": ServiceSpec("owned")}, {"vla": RoleBinding("v", ("predict_actions",))}, registry
        ) as runtime:
            with pytest.raises(ValueError, match="bad health"):
                runtime.role("vla").call(None)
    process.terminate.assert_called_once()
    process.wait.assert_called_once()
    assert "--checkpoint" in spawn.call_args.args[0]
    assert adapter.log.closed


def test_config_load_build_and_unknown_adapter(tmp_path):
    from robouse_rsi.config.pipeline import PipelineConfig

    data = {
        "benchmark": {"name": "robodojo"},
        "agent": {"policy_family": "icl"},
        "services": {
            "model": {
                "adapter": "chat_http",
                "settings": {"endpoint": "http://localhost", "model": "test"},
            }
        },
        "bindings": {"planner": {"service": "model", "operation": "generate"}},
    }
    path = tmp_path / "pipeline.json"
    path.write_text(json.dumps(data))
    config = PipelineConfig.load(path)
    with build_services(config) as services:
        assert services.describe()["planner"]["operations"] == ["generate"]
    with pytest.raises(ValueError, match="unknown service"):
        parse_services({}, data["bindings"])
    data["services"]["model"]["adapter"] = "imaginary"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="unknown service adapter"):
        build_services(PipelineConfig.load(path))


def test_mutable_profiles_are_isolated_from_adapter_changes():
    adapter = Recorder()

    def call(operation, payload, options, context):
        options["nested"].append("changed")

    adapter.call = call
    registry = AdapterRegistry()
    registry.register("test", lambda spec: adapter)
    profile = {"nested": ["initial"]}
    with ServiceRuntime(
        {"m": ServiceSpec("test")}, {"planner": RoleBinding("m", ("generate",), profile)}, registry
    ) as runtime:
        runtime.role("planner").call(None)
        assert runtime.bindings["planner"].profile == {"nested": ["initial"]}
    assert profile == {"nested": ["initial"]}


def test_thread_bound_environment_rejects_worker_thread():
    adapter = ObjectAdapter({"observe": lambda _: None}, thread_bound=True)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(adapter.call, "observe", None, {}, None)
        with pytest.raises(RuntimeError, match="thread"):
            future.result()


def test_model_api_preserves_allowlist_when_using_services():
    from robouse_rsi.execution.tools.api import ModelAPI

    role = Mock()
    api = ModelAPI(service=role)
    api.state()
    role.call.assert_called_once_with({}, operation="read_state")
    with pytest.raises(ValueError, match="not a model-visible"):
        api._call("shutdown")


def test_legacy_cli_does_not_silently_ignore_bindings():
    from robouse_rsi.cli.dispatch import run

    with pytest.raises(ValueError, match="do not consume service bindings"):
        run(
            "run",
            ["--config", str(asset_file("robouse_rsi/config/services.example.json")), "--dry-run"],
        )
