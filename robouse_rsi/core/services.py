"""Service contracts shared by runtime and external adapters."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from threading import Event
from typing import Any, Protocol


@dataclass(frozen=True)
class ServiceSpec:
    """Select an adapter factory and supply its instance settings."""

    adapter: str
    settings: Mapping[str, Any] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class RoleBinding:
    """Map a workflow role to a named service, its allowed operations, and call options."""

    service: str
    operations: tuple[str, ...]
    profile: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CallContext:
    """Identify the caller and session and carry the cancellation signal for one request."""

    role: str
    session: str
    request_id: str
    cancel: Event | None = field(default=None, repr=False, compare=False)


class ServiceAdapter(Protocol):
    """Lifecycle and call interface implemented by services managed by the runtime."""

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
    """Build service adapters by name from the factories registered in this runtime."""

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


class BaseAdapter:
    """Lifecycle defaults for adapters that only need to implement their service operations."""

    operations = frozenset()
    read_operations = frozenset()
    exclusive = False

    def start(self):
        pass

    def ready(self):
        return True

    def call(self, operation, payload, options, context):
        raise NotImplementedError(
            f"{type(self).__name__} does not implement service operation {operation!r}"
        )

    def close(self):
        pass
