"""Service lifecycle, serialization and role routing."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from threading import Condition, Event, RLock, local
from typing import Any
from uuid import uuid4

from robouse_rsi.core.services import AdapterRegistry, CallContext, RoleBinding, ServiceSpec


class ServiceRuntime:
    """One instance per service; per-service serialization and owned cleanup.

    Construction validates bindings without starting processes or contacting APIs.
    A service starts lazily on first use. An exclusive environment keeps its owner
    until runtime shutdown; use another runtime for another episode/controller.
    """

    def __init__(
        self,
        services: Mapping[str, ServiceSpec],
        bindings: Mapping[str, RoleBinding],
        registry: AdapterRegistry,
        *,
        recorder=None,
        close_timeout=30.0,
    ):
        import math

        if (
            not isinstance(close_timeout, (int, float))
            or not math.isfinite(close_timeout)
            or close_timeout <= 0
        ):
            raise ValueError("close_timeout must be finite and positive")
        self.close_timeout = float(close_timeout)
        self.cancel_event = Event()
        self._cleanup_errors = []
        self._cleanup_running = False
        self.recorder = recorder
        self.definitions = deepcopy(dict(services))
        self.bindings = deepcopy(dict(bindings))
        self._adapters = {name: registry.create(spec) for name, spec in services.items()}
        self._condition = Condition(RLock())
        self._service_locks = {name: RLock() for name in self._adapters}
        self._active = 0
        self._closing = False
        self._calling = local()
        self._started: list[str] = []
        self._owners: dict[str, str] = {}
        self._closed = False
        for role, binding in self.bindings.items():
            if binding.service not in self._adapters:
                raise ValueError(f"{role}: unknown service {binding.service}")
            adapter = self._adapters[binding.service]
            if not binding.operations or set(binding.operations) - adapter.operations:
                raise ValueError(f"{role}: unsupported operations {binding.operations}")

    def role(self, name: str, *, session: str | None = None) -> RoleClient:
        if name not in self.bindings:
            raise ValueError(f"unknown role: {name}")
        return RoleClient(self, name, session or uuid4().hex)

    def describe(self) -> dict[str, Any]:
        # Deliberately excludes connection settings, credentials and profile data.
        return {
            role: {"service": binding.service, "operations": list(binding.operations)}
            for role, binding in self.bindings.items()
        }

    def invoke(self, role, session, operation, payload, options):
        from robouse_rsi.core.recording import current_sink

        recorder = self.recorder or current_sink()
        if recorder is None:
            return self._invoke(role, session, operation, payload, options)
        binding = self.bindings[role]
        spec = self.definitions[binding.service]
        operations = self._adapters[binding.service].operations
        if operation == "generate" or "next" in operations and "finish" in operations:
            category = "llm"
        elif (
            "predict_actions" in operations
            or "get_action" in operations
            and spec.adapter != "icl_rpc"
        ):
            category = "policy"
        elif {"observe", "execute", "result"} & operations or operation in {
            "execute_plan",
            "move_to",
            "back_project",
            "view_env_state",
        }:
            category = "benchmark"
        else:
            category = "runtime"
        parameters = dict(options)
        if "directory" in parameters:
            parameters["directory"] = str(recorder.workspace / Path(parameters["directory"]).name)
        if "output" in parameters:
            parameters["output"] = str(recorder.workspace / (uuid4().hex + ".json"))
        request_id = uuid4().hex
        return recorder.call(
            category,
            operation,
            lambda: self._invoke(role, session, operation, payload, parameters, request_id),
            payload,
            role=role,
            operation_id=request_id,
            output_transform=(
                lambda result: {
                    "recorded_separately": True,
                    "result": result.get("result"),
                    "transitions": len(result.get("transitions", [])),
                }
            )
            if operation == "execution_trace" and recorder.experiment.mode == "standard"
            else None,
            metadata={
                "service_id": binding.service,
                "session_id": session,
                "adapter": spec.adapter,
                "model": spec.settings.get("model"),
                "settings": spec.settings,
                "options": {**binding.profile, **parameters},
                "visibility": "adapter_input_output",
            },
        )

    def _invoke(
        self,
        role: str,
        session: str,
        operation: str,
        payload: Any,
        options: Mapping[str, Any],
        request_id=None,
    ) -> Any:
        # Reserve an invocation before releasing the lifecycle lock. Shutdown rejects
        # new work and waits for all accepted calls (including queued calls) to finish.
        with self._condition:
            if self._closed or self._closing:
                raise RuntimeError("service runtime is closed")
            if role not in self.bindings:
                raise ValueError(f"unknown role: {role}")
            binding = self.bindings[role]
            if operation not in binding.operations:
                raise ValueError(f"{role} cannot call {operation}")
            self._active += 1
        self._calling.depth = getattr(self._calling, "depth", 0) + 1
        try:
            name = binding.service
            with self._service_locks[name]:
                if self.cancel_event.is_set():
                    raise RuntimeError("Service invocation cancelled")
                adapter = self._adapters[name]
                writes = adapter.exclusive and operation not in adapter.read_operations
                if writes:
                    owner = self._owners.get(name)
                    if owner is not None and owner != session:
                        raise RuntimeError(
                            f"service {name} already has a different execution session"
                        )
                if name not in self._started:
                    try:
                        adapter.start()
                        if not adapter.ready():
                            raise RuntimeError(f"service {name} is not ready")
                    except BaseException as error:
                        try:
                            adapter.close()
                        except Exception as cleanup_error:
                            if hasattr(error, "add_note"):
                                error.add_note(
                                    f"Startup cleanup failed: {type(cleanup_error).__name__}"
                                )
                        raise
                    with self._condition:
                        self._started.append(name)
                if writes:
                    self._owners[name] = session
                parameters = deepcopy({**binding.profile, **options})
                return adapter.call(
                    operation,
                    payload,
                    parameters,
                    CallContext(role, session, request_id or uuid4().hex, self.cancel_event),
                )
        finally:
            self._calling.depth -= 1
            with self._condition:
                self._active -= 1
                self._condition.notify_all()

    def cancel(self) -> None:
        """Signal cooperative cancellation; no adapter is closed under an active call."""
        self.cancel_event.set()

    def close(self, *, timeout=None) -> None:
        """Bound the wait for active calls, preserving adapter thread affinity.

        After a timeout, new calls remain disabled and cancellation is signalled.
        Call close again after active work stops to release owned resources.
        Adapter.close must itself implement bounded transport/process cleanup.
        """
        import math

        if getattr(self._calling, "depth", 0):
            raise RuntimeError("Cannot close service runtime from inside its own invocation")
        limit = self.close_timeout if timeout is None else timeout
        if type(limit) not in (int, float) or not math.isfinite(limit) or limit <= 0:
            raise ValueError("close timeout must be finite and positive")
        with self._condition:
            if self._closed:
                return
            self._closing = True
            self._condition.notify_all()
            if not self._condition.wait_for(
                lambda: self._closed or (self._active == 0 and not self._cleanup_running),
                timeout=limit,
            ):
                self.cancel()
                raise TimeoutError(
                    "Service shutdown timed out; cancellation signalled; retry close after active calls stop"
                )
            if self._closed:
                return
            self._cleanup_running = True
            started = list(reversed(self._started))
        try:
            for name in started:
                try:
                    self._adapters[name].close()
                except Exception as error:
                    self._cleanup_errors.append(error)
        finally:
            with self._condition:
                self._started.clear()
                self._owners.clear()
                self._closed = True
                self._condition.notify_all()
        if self._cleanup_errors:
            raise RuntimeError("service cleanup failed") from self._cleanup_errors[0]

    def __enter__(self) -> ServiceRuntime:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


@dataclass(frozen=True)
class RoleClient:
    runtime: ServiceRuntime
    name: str
    session: str

    def call(self, payload: Any = None, *, operation: str | None = None, **options: Any) -> Any:
        operations = self.runtime.bindings[self.name].operations
        if operation is None:
            if len(operations) != 1:
                raise ValueError("operation is required for a role with multiple operations")
            operation = operations[0]
        return self.runtime.invoke(self.name, self.session, operation, payload, options)
