import json
from threading import Thread
from time import sleep
from types import SimpleNamespace

import pytest

from robouse_rsi.core.services import ServiceSpec
from robouse_rsi.integrations.providers.file_relay import FileRelayAdapter


def test_exchange_and_evidence(tmp_path):
    adapter = FileRelayAdapter(
        ServiceSpec(
            "file_relay", {"directory": str(tmp_path / "exchange"), "timeout": 2, "max_requests": 1}
        )
    )
    adapter.start()

    def respond():
        while not list(adapter.root.glob("*.request.json")):
            sleep(0.01)
        request = next(adapter.root.glob("*.request.json"))
        data = json.loads(request.read_text())
        (adapter.root / (data["id"] + ".response.json")).write_text(
            json.dumps({"id": data["id"], "result": {"ok": True}})
        )

    thread = Thread(target=respond)
    thread.start()
    try:
        result = adapter.call(
            "generate",
            {
                "prompt": "probe",
                "schema": {
                    "type": "object",
                    "properties": {"ok": {"type": "boolean"}},
                    "required": ["ok"],
                },
            },
            {"directory": str(tmp_path / "evidence")},
            SimpleNamespace(role="planner"),
        )
        assert result == {"ok": True}
        assert (adapter.root / "call-000001.request.json").exists()
        with pytest.raises(RuntimeError, match="budget"):
            adapter.call("generate", {}, {}, SimpleNamespace(role="planner"))
    finally:
        thread.join(timeout=3)


def test_timeout_marks_cancel_without_retry(tmp_path):
    adapter = FileRelayAdapter(
        ServiceSpec("file_relay", {"directory": str(tmp_path), "timeout": 0.05})
    )
    with pytest.raises(TimeoutError):
        adapter.call("generate", {"schema": {}}, {}, SimpleNamespace(role="planner"))
    assert len(list(adapter.root.glob("*.request.json"))) == 1
    assert len(list(adapter.root.glob("*.cancel"))) == 1


def test_worker_uses_registry_and_returns_provider_evidence(tmp_path):
    from robouse_rsi.core.recording import record_evidence, recording_scope
    from robouse_rsi.core.services import BaseAdapter
    from robouse_rsi.integrations.registry import AdapterRegistry
    from robouse_rsi.runtime.services.file_relay import Evidence, serve_exchange

    class Provider(BaseAdapter):
        operations = frozenset({"generate"})

        def call(self, operation, payload, options, context):
            record_evidence("llm", "request.submitted", **payload, model="test-provider")
            record_evidence(
                "llm",
                "response.received",
                body={"raw_text": '{"ok":true}'},
                usage={"input_tokens": 3, "output_tokens": 2},
            )
            return {"ok": True}

    registry = AdapterRegistry()
    registry.register("test", lambda spec: Provider())
    config = {
        "directory": str(tmp_path),
        "services": {"m": {"adapter": "test"}},
        "bindings": {"model": {"service": "m", "operation": "generate"}},
        "max_requests": 1,
        "timeout": 3,
    }
    thread = Thread(target=serve_exchange, args=(config,), kwargs={"registry": registry})
    thread.start()
    adapter = FileRelayAdapter(ServiceSpec("file_relay", {"directory": str(tmp_path)}))
    evidence = Evidence()
    try:
        with recording_scope(evidence):
            value = adapter.call(
                "generate",
                {"prompt": "probe", "schema": {"type": "object"}},
                {"timeout": 2},
                SimpleNamespace(role="verifier"),
            )
        assert value == {"ok": True}
        assert [e["event"] for e in evidence.events] == ["request.submitted", "response.received"]
        assert evidence.events[1]["data"]["usage"]["input_tokens"] == 3
        request = json.loads(next(adapter.root.glob("*.request.json")).read_text())
        assert request["role"] == "verifier"
    finally:
        thread.join(timeout=4)
    assert not thread.is_alive()


def test_wrong_response_is_not_accepted(tmp_path):
    adapter = FileRelayAdapter(ServiceSpec("file_relay", {"directory": str(tmp_path)}))
    adapter.start()
    (adapter.root / "call-000001.response.json").write_text(
        json.dumps({"id": "wrong", "result": {}})
    )
    with pytest.raises(ValueError, match="Mismatched"):
        adapter.call(
            "generate", {"prompt": "probe", "schema": {}}, {}, SimpleNamespace(role="planner")
        )


def test_worker_claims_only_unhandled_requests_within_budget(tmp_path):
    from robouse_rsi.core.services import BaseAdapter
    from robouse_rsi.integrations.registry import AdapterRegistry
    from robouse_rsi.runtime.services.file_relay import serve_exchange

    class UnreachableProvider(BaseAdapter):
        operations = frozenset({"generate"})

        def call(self, *args, **kwargs):
            pytest.fail("An expired request reached the provider")

    registry = AdapterRegistry()
    registry.register("test", lambda spec: UnreachableProvider())
    config = {
        "directory": str(tmp_path),
        "services": {"m": {"adapter": "test"}},
        "bindings": {"model": {"service": "m", "operation": "generate"}},
        "max_requests": 1,
    }

    session = tmp_path / "session-test"
    session.mkdir()
    for number in range(1, 6):
        request_id = f"call-{number:06d}"
        (session / f"{request_id}.request.json").write_text(
            json.dumps({"id": request_id, "deadline": 0, "role": "planner", "payload": {}})
        )
    existing_response = session / "call-000001.response.json"
    existing_response.write_text('{"result": "previous"}')
    (session / "call-000002.cancel").touch()
    (session / "call-000003.claim").touch()

    assert serve_exchange(config, registry=registry) == {"requests": 1}
    assert existing_response.read_text() == '{"result": "previous"}'
    assert sorted(p.name for p in session.glob("*.claim")) == [
        "call-000003.claim",
        "call-000004.claim",
    ]
    assert sorted(p.name for p in session.glob("*.response.json")) == [
        "call-000001.response.json",
        "call-000004.response.json",
    ]
    assert json.loads((session / "call-000004.response.json").read_text()) == {
        "id": "call-000004",
        "error": "TimeoutError: Request expired before dispatch",
        "evidence": [],
    }
