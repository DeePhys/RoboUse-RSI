"""Service lifecycle and role routing, independent of model/benchmark protocols."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from threading import Condition, RLock, local
from typing import Any, Protocol
from uuid import uuid4


@dataclass(frozen=True)
class ServiceSpec:
    adapter: str
    settings: Mapping[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class RoleBinding:
    service: str
    operations: tuple[str, ...]
    profile: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CallContext:
    role: str
    session: str
    request_id: str


class ServiceAdapter(Protocol):
    operations: frozenset[str]
    # Exclusive services are owned by one session. Read operations may be shared.
    exclusive: bool
    read_operations: frozenset[str]

    def start(self) -> None: ...
    def ready(self) -> bool: ...
    def call(
        self, operation: str, payload: Any, options: Mapping[str, Any], context: CallContext
    ) -> Any: ...
    def close(self) -> None: ...


class AdapterRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, Callable[[ServiceSpec], ServiceAdapter]] = {}

    def register(self, name: str, factory: Callable[[ServiceSpec], ServiceAdapter]) -> None:
        if name in self._factories:
            raise ValueError(f"adapter already registered: {name}")
        self._factories[name] = factory

    def create(self, spec: ServiceSpec) -> ServiceAdapter:
        if spec.adapter not in self._factories:
            raise ValueError(f"unknown service adapter: {spec.adapter}")
        return self._factories[spec.adapter](spec)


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
    ):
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
            role: {"service": b.service, "operations": list(b.operations)}
            for role, b in self.bindings.items()
        }

    def invoke(
        self, role: str, session: str, operation: str, payload: Any, options: Mapping[str, Any]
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
                    operation, payload, parameters, CallContext(role, session, uuid4().hex)
                )
        finally:
            self._calling.depth -= 1
            with self._condition:
                self._active -= 1
                self._condition.notify_all()

    def close(self) -> None:
        if getattr(self._calling, "depth", 0):
            raise RuntimeError("Cannot close service runtime from inside its own invocation")
        with self._condition:
            if self._closing:
                self._condition.wait_for(lambda: self._closed)
                return
            if self._closed:
                return
            self._closing = True
            self._condition.notify_all()
            self._condition.wait_for(lambda: self._active == 0)
            started = list(reversed(self._started))
        errors = []
        try:
            for name in started:
                try:
                    self._adapters[name].close()
                except Exception as error:
                    errors.append(error)
        finally:
            with self._condition:
                self._started.clear()
                self._owners.clear()
                self._closed = True
                self._condition.notify_all()
        if errors:
            raise RuntimeError("service cleanup failed") from errors[0]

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
