"""Behavioral boundaries for robot, runtime, services, tools and generic utilities."""

import io
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError

import numpy as np
import pytest

from robouse_rsi.core.decisions import Capability, ToolCall, ToolExecutionContext
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.core.types import Action, ActionChunk, ExecutionReceipt, Observation
from robouse_rsi.execution.actions.candidates import CosmosCallConfig
from robouse_rsi.execution.actions.candidates_run import ChunkResult, run_best_of_k_closed_loop
from robouse_rsi.execution.tools import ModelAPI
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.integrations.transport.policy import dispatch_for
from robouse_rsi.robotics.representations.chunks import native_chunk
from robouse_rsi.runtime.services import AdapterRegistry, RoleBinding, ServiceRuntime, ServiceSpec
from robouse_rsi.utils.io.json import atomic_write_json


def test_icl_is_composed_by_runtime_and_not_loaded_as_a_native_model(monkeypatch):
    from robouse_rsi.integrations.models.loading import load_model
    from robouse_rsi.methods.robo_icl import policy
    from robouse_rsi.runtime.launch.policy import load_policy

    factory = Mock(return_value=object())
    monkeypatch.setattr(policy, "ICLAgent", factory)
    with pytest.raises(ValueError, match="native model"):
        load_model("icl")
    with pytest.raises(ValueError, match="supports"):
        load_policy("icl", benchmark="robocasa")
    factory.assert_not_called()
    assert (
        load_policy("icl", {"memory_strategy": "full"}, benchmark="robodojo")
        is factory.return_value
    )
    factory.assert_called_once_with({"memory_strategy": "full"})


def test_candidate_loop_stops_at_actual_partial_execution():
    client = Mock()

    def infer(obs, instruction, **kwargs):
        assert obs == {"step": 0} and instruction == "pick"
        return SimpleNamespace(
            request_id=kwargs["request_id"],
            seeds=np.array([10, 11], dtype=np.int64),
            actions=np.array([[[1.0]] * 4, [[2.0]] * 4], dtype=np.float64),
            values=np.array([0.0, 1.0], dtype=np.float64),
            future_images=None,
        )

    client.infer.side_effect = infer
    execute = Mock(return_value=ChunkResult({"step": 1}, 1, stop=True))
    result = run_best_of_k_closed_loop(
        client,
        observation={"step": 0},
        task_description="pick",
        num_chunks=3,
        num_candidates=2,
        base_seed=10,
        step_chunk=execute,
        request_prefix="trial",
        config=CosmosCallConfig(chunk_size=4, num_open_loop_steps=2, action_dim=1),
    )
    assert result["steps"] == 1 and result["chunks"] == 1 and result["stopped_early"]
    assert result["seeds"] == [11]
    np.testing.assert_array_equal(execute.call_args.args[0], [[2.0], [2.0]])
    client.infer.assert_called_once()


def test_action_snapshots_and_execution_notes_survive_dispatch():
    from robouse_rsi.execution.actions.capabilities import RobotCapabilities

    rows = [{"joint": np.array([1.0])}]
    snapshot = native_chunk(rows)
    rows[0]["joint"][0] = 8
    assert snapshot.actions[0].parameters["joint"][0] == 1
    env = SimpleNamespace(step=0)
    codec = Mock()
    codec.observe.side_effect = lambda e: Observation("pick", e.step)
    codec.episode_done.return_value = False

    def execute(e, chunk):
        assert chunk.execution_note == "correct grasp"
        e.step += 1
        return ExecutionReceipt(1, 1, "completed", final_step=e.step)

    codec.execute.side_effect = execute
    binding = RobotCapabilities(env, codec)
    context = ToolExecutionContext("call", binding.observe(), lambda: False, Mock())
    outcome = binding._execute(
        ActionChunk((Action("arm", "move"),), execution_note="correct grasp"),
        context,
    )
    assert outcome.executed_steps == 1
    assert context.record.call_args.args[0]["observation_after"].step == 1


def test_cancelled_primitive_never_invokes_controller():
    from robouse_rsi.execution.actions.capabilities import register_primitive

    registry, invoke, observe = CapabilityRegistry(), Mock(), Mock()
    register_primitive(
        registry,
        spec=Capability("move", "", {"type": "object"}, "motion"),
        invoke=invoke,
        observe=observe,
    )
    _, handler = registry.resolve(ToolCall("id", "move"))
    outcome = handler({}, ToolExecutionContext("id", Observation("", 0), lambda: True, Mock()))
    assert outcome.status == "cancelled" and outcome.executed_steps == 0
    invoke.assert_not_called()
    observe.assert_not_called()


def test_independent_services_progress_while_shared_service_serializes():
    entered, release = threading.Event(), threading.Event()

    class Adapter(BaseAdapter):
        operations = frozenset({"generate"})

        def call(self, operation, payload, options, context):
            if payload == "blocking":
                entered.set()
                assert release.wait(5)
            return payload

    registry = AdapterRegistry()
    registry.register("test", lambda _: Adapter())
    with (
        ServiceRuntime(
            {name: ServiceSpec("test") for name in ("a", "b")},
            {name: RoleBinding(name, ("generate",)) for name in ("a", "b")},
            registry,
        ) as runtime,
        ThreadPoolExecutor(max_workers=3) as pool,
    ):
        a, b = runtime.role("a"), runtime.role("b")
        first = pool.submit(a.call, "blocking")
        try:
            assert entered.wait(2)
            shared = pool.submit(a.call, "shared")
            independent = pool.submit(b.call, "independent")
            assert independent.result(timeout=2) == "independent"
            with pytest.raises(FutureTimeout):
                shared.result(timeout=0.05)
        finally:
            release.set()
        assert first.result(timeout=2) == "blocking"
        assert shared.result(timeout=2) == "shared"


def test_service_shutdown_waits_for_accepted_work_and_rejects_new_work():
    entered, release = threading.Event(), threading.Event()
    closed = Mock()

    class Adapter(BaseAdapter):
        operations = frozenset({"generate"})
        close = closed

        def call(self, *args):
            entered.set()
            assert release.wait(5)
            return "finished"

    registry = AdapterRegistry()
    registry.register("test", lambda _: Adapter())
    runtime = ServiceRuntime(
        {"s": ServiceSpec("test")}, {"a": RoleBinding("s", ("generate",))}, registry
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = pool.submit(runtime.role("a").call)
        try:
            assert entered.wait(2)
            shutdown = pool.submit(runtime.close)
            with runtime._condition:
                # close must reject new work before waiting on this active invocation.
                assert runtime._condition.wait_for(lambda: runtime._closing, timeout=2)
            with pytest.raises(RuntimeError, match="closed"):
                runtime.role("a").call()
            closed.assert_not_called()
        finally:
            release.set()
        assert result.result(timeout=2) == "finished"
        shutdown.result(timeout=2)
    runtime.close()
    closed.assert_called_once()


def test_atomic_policy_prediction_cannot_observe_another_clients_input():
    entered, release = threading.Event(), threading.Event()

    class Model:
        def update_obs(self, observation):
            self.observation = observation
            if observation == "first":
                entered.set()
                assert release.wait(5)

        def get_action(self):
            return self.observation

    dispatch = dispatch_for(Model())
    assert "predict_actions" in dispatch("healthz", (), {})["operations"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(dispatch, "predict_actions", ("first",), {})
        try:
            assert entered.wait(2)
            second = pool.submit(dispatch, "predict_actions", ("second",), {})
            with pytest.raises(FutureTimeout):
                second.result(timeout=0.05)
        finally:
            release.set()
        assert first.result(timeout=2) == "first"
        assert second.result(timeout=2) == "second"


@pytest.mark.parametrize(
    "operation,parameters",
    [
        ("move_to", {"xyz": [True, 0, 0]}),
        ("move_to", {"xyz": ["1", 0, 0]}),
        ("move_to", {"xyz": [0, 0, 0], "gripper": "invalid"}),
        ("move_to", {"xyz": [0, 0, 0], "gripper": float("nan")}),
        ("move_to", {"xyz": [0, 0, 0], "gripper": 2}),
        ("unproject", {"row": -1, "col": 0}),
        ("unproject", {"row": 0.5, "col": 0}),
        ("unproject", {"row": True, "col": 0}),
    ],
)
def test_invalid_tools_never_reach_rpc(operation, parameters):
    service = Mock()
    with pytest.raises(ValueError):
        ModelAPI(service=service).invoke(operation, **parameters)
    service.call.assert_not_called()


def test_resolved_tool_spec_cannot_mutate_registry_contract():
    registry = CapabilityRegistry()
    registry.register(Capability("tool", "", {"type": "object", "required": ["x"]}), Mock())
    spec, _ = registry.resolve(ToolCall("id", "tool", {"x": 1}))
    spec.parameters["required"].clear()
    import jsonschema

    with pytest.raises(jsonschema.ValidationError):
        registry.resolve(ToolCall("id2", "tool", {}))


def test_atomic_json_concurrent_writers_and_failure_preserve_complete_document(
    tmp_path, monkeypatch
):
    import robouse_rsi.utils.io.json as module

    path = tmp_path / "result.json"
    barrier = threading.Barrier(2)
    dump = module.json.dump

    def together(*args, **kwargs):
        barrier.wait(timeout=3)
        return dump(*args, **kwargs)

    monkeypatch.setattr(module.json, "dump", together)
    with ThreadPoolExecutor(max_workers=2) as pool:
        writes = [pool.submit(atomic_write_json, path, {"value": [n] * 100}) for n in (1, 2)]
        for write in writes:
            write.result(timeout=4)
    saved = path.read_text()
    assert json.loads(saved) in ({"value": [1] * 100}, {"value": [2] * 100})
    monkeypatch.setattr(module.json, "dump", dump)
    with pytest.raises(ValueError):
        atomic_write_json(path, {"value": float("nan")})
    assert path.read_text() == saved
    assert list(tmp_path.iterdir()) == [path]


def budget_fixture():
    return SimpleNamespace(
        budget_poisoned=False,
        max_requests=2,
        request_count=0,
        max_total_tokens=100,
        reported_tokens=0,
        pending_reserved_tokens=0,
        reserved_tokens=0,
        max_seconds=10,
        started=time.monotonic(),
        request_timeout_s=2,
        api_key="test-secret",
        endpoint="https://unused.invalid/v1/responses",
        payload_metrics=lambda _: {"reserved_tokens": 30},
        _time_limit_reached=lambda: False,
        _log=Mock(),
    )


def test_request_budget_reserves_and_settles_without_owning_transport(monkeypatch):
    from robouse_rsi.execution.policies import requests

    state = budget_fixture()
    transport = Mock(return_value={"usage": {"input_tokens": 5, "output_tokens": 3}})
    monkeypatch.setattr(requests, "send_request", transport)
    requests.request(state, {"input": []})
    assert (state.request_count, state.reported_tokens, state.pending_reserved_tokens) == (1, 8, 0)
    assert state.reserved_tokens == 30
    state.max_requests = 1
    with pytest.raises(requests.BudgetExceeded):
        requests.request(state, {"input": []})
    transport.assert_called_once()


@pytest.mark.parametrize("failure", ["transport", "usage"])
def test_uncertain_or_invalid_usage_preserves_reservation_and_blocks_next_call(
    monkeypatch, failure
):
    from robouse_rsi.execution.policies import requests
    from robouse_rsi.integrations.providers.responses_http import RequestTransportError

    state = budget_fixture()
    transport = Mock(return_value={"usage": {"input_tokens": True, "output_tokens": 1}})
    if failure == "transport":
        transport.side_effect = RequestTransportError("timeout", retryable=True)
    monkeypatch.setattr(requests, "send_request", transport)
    with pytest.raises((requests.BudgetExceeded, RequestTransportError)):
        requests.request(state, {})
    assert state.budget_poisoned and state.pending_reserved_tokens == 30
    with pytest.raises(requests.BudgetExceeded):
        requests.request(state, {})
    transport.assert_called_once()


@pytest.mark.parametrize("encoding", ["json", "sse", "http_error"])
def test_responses_transport_is_stateless_and_preserves_protocol_errors(monkeypatch, encoding):
    from robouse_rsi.integrations.providers import responses_http as transport

    response = {
        "id": "response",
        "status": "completed",
        "output": [],
        "usage": {"input_tokens": 1, "output_tokens": 2},
    }
    if encoding == "json":
        reply = io.BytesIO(json.dumps(response).encode())
        reply.headers = {"Content-Type": "application/json"}
    else:
        reply = io.BytesIO(
            (
                "data: " + json.dumps({"type": "response.completed", "response": response}) + "\n\n"
            ).encode()
        )
        reply.headers = {"Content-Type": "text/event-stream"}
    opener = Mock(return_value=reply)
    if encoding == "http_error":
        opener.side_effect = HTTPError(
            "https://unused.invalid",
            429,
            "busy",
            {"Retry-After": "2"},
            io.BytesIO(b'{"error":{"code":"rate_limit_exceeded"}}'),
        )
    monkeypatch.setattr(transport.urllib.request, "urlopen", opener)
    records = []
    kwargs = {
        "endpoint": "https://unused.invalid/v1/responses",
        "api_key": "test-secret",
        "on_event": lambda event, fields: records.append((event, fields)),
    }
    if encoding == "http_error":
        with pytest.raises(transport.RequestTransportError) as caught:
            transport.send_request({"input": []}, **kwargs)
        assert caught.value.retryable and caught.value.retry_after_s == 2
    else:
        assert transport.send_request({"input": []}, **kwargs) == response
    assert "test-secret" not in repr(records)
    assert records[0][0] == "request"


@pytest.mark.parametrize("name", ["pi05", "robotwin"])
def test_vendor_server_start_failure_closes_owned_model(monkeypatch, name):
    from robouse_rsi.runtime.launch import model_servers

    model = Mock()
    monkeypatch.setattr(model_servers, "load_model", lambda *a, **k: model)
    transport = model_servers.pi05 if name == "pi05" else model_servers.robotwin
    monkeypatch.setattr(transport, "serve", Mock(side_effect=OSError("port busy")))
    args = SimpleNamespace(
        checkpoint="weights",
        device="cpu",
        host="127.0.0.1",
        port=10000,
        no_warmup=True,
        train_config="test",
        model_name="test",
        checkpoint_id=0,
        pi0_step=10,
    )
    with pytest.raises(OSError, match="port busy"):
        getattr(model_servers, "run_" + name)(args)
    model.close.assert_called_once()


@pytest.mark.parametrize("bad", [None, True, "0", np.array(0), [True] * 6])
def test_native_action_validation_rejects_malformed_vectors(bad):
    from robouse_rsi.robotics.representations.conversion import validate_actions

    with pytest.raises(ValueError):
        validate_actions([{"mode": "joint", "left": bad, "left_gripper": 1}])
