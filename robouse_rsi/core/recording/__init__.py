"""Experiment event contracts and optional, context-local evidence hooks.

No storage or runtime dependency: integrations can report the exact public
request they submit without owning experiment files.
"""

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Protocol

SCHEMA_VERSION = "1.0"
CATEGORIES = frozenset({"llm", "policy", "benchmark", "runtime"})


def execution_status(reason):
    if reason in {"running", "not_started", "incomplete"}:
        return reason
    if reason in {"cancelled", "interrupted"}:
        return "interrupted"
    if "budget" in reason:
        return "budget_exhausted"
    if reason in {"error", "failed", "infrastructure_error", "scored_with_error"}:
        return "error"
    return "completed"


@dataclass(frozen=True)
class ExperimentEvent:
    run_id: str
    episode_id: str
    event_id: str
    sequence: int
    timestamp: str
    category: str
    event: str
    role: str | None
    operation_id: str | None
    parent_operation_id: str | None
    links: Mapping[str, Any] = field(default_factory=dict)
    data: Mapping[str, Any] = field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION


class EvidenceSink(Protocol):
    def event(self, category, event, **values): ...


_sink = ContextVar("robouse_rsi_evidence_sink", default=None)
_operation = ContextVar("robouse_rsi_recording_operation", default=None)
_role = ContextVar("robouse_rsi_recording_role", default=None)


def current_operation():
    return _operation.get()


def current_sink():
    return _sink.get()


@contextmanager
def recording_scope(sink, operation_id=None, role=None):
    tokens = (_sink.set(sink), _operation.set(operation_id), _role.set(role))
    try:
        yield
    finally:
        _role.reset(tokens[2])
        _operation.reset(tokens[1])
        _sink.reset(tokens[0])


def record_evidence(category, event, **data):
    sink = _sink.get()
    if sink is not None:
        sink.event(category, event, operation_id=_operation.get(), role=_role.get(), data=data)
