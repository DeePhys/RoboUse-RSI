"""Serve a shared-directory model exchange using the normal service registry."""

import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.services import parse_services
from robouse_rsi.core.recording import recording_scope
from robouse_rsi.integrations.transport.file_exchange import write_message
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry


class Evidence:
    """Collect provider request and response events to send back to the caller."""

    def __init__(self, workspace=None):
        self.events = []
        self.workspace = Path(workspace or ".")

    def call(self, category, operation, invoke, payload, **metadata):
        # Only collect provider evidence in transit; the caller owns experiment records.
        with recording_scope(self, metadata.get("operation_id"), metadata.get("role")):
            return invoke()

    def event(self, category, event, **values):
        if category == "llm" and event in {"request.submitted", "response.received"}:
            self.events.append({"event": event, "data": values.get("data", {})})


def _resolve_services(config):
    allowed = {"directory", "services", "bindings", "role", "timeout", "max_requests"}
    if set(config) - allowed:
        raise ValueError("Unknown file relay worker configuration")

    definitions, bindings = parse_services(config["services"], config["bindings"])
    role = config.get("role", "model")
    if role not in bindings or "generate" not in bindings[role].operations:
        raise ValueError("File relay worker needs a generate role")
    if any(spec.adapter == "file_relay" for spec in definitions.values()):
        raise ValueError("A file relay worker cannot forward to another file relay")
    return definitions, bindings, role


def _worker_limits(config) -> tuple[float, int]:
    timeout = config.get("timeout", 600)
    max_requests = config.get("max_requests", 16)

    if type(timeout) not in (int, float) or not 0 < timeout <= 86400:
        raise ValueError("Worker timeout must be in (0,86400]")
    if type(max_requests) is not int or max_requests < 1:
        raise ValueError("max_requests must be positive")
    return timeout, max_requests


def _claim_requests(directory: Path) -> Iterator[tuple[Path, str]]:
    """Scan once, claiming each pending request just before yielding it."""
    for path in sorted(directory.glob("session-*/call-*.request.json")):
        request_id = path.name.removesuffix(".request.json")
        if path.with_name(request_id + ".response.json").exists():
            continue
        if path.with_name(request_id + ".cancel").exists():
            continue

        try:
            path.with_name(request_id + ".claim").touch(exist_ok=False)
        except FileExistsError:
            continue
        yield path, request_id


def _respond(
    path: Path,
    request_id: str,
    services: ServiceRuntime,
    role: str,
    worker_deadline: float,
    cancelled: Callable[[], bool],
) -> None:
    """Publish the provider result or error together with the recorded evidence."""
    evidence = Evidence(path.parent)
    answer = {"id": request_id}
    try:
        request = json.loads(path.read_text())
        if request["id"] != request_id:
            raise ValueError("Mismatched request id")

        # Request deadlines use wall time. The worker measures its own budget monotonically.
        remaining = min(request["deadline"] - time.time(), worker_deadline - time.monotonic())
        if remaining <= 0 or cancelled():
            raise TimeoutError("Request expired before dispatch")

        options = {
            **request.get("options", {}),
            "timeout": remaining,
            "directory": str(path.with_name(request_id + ".provider")),
        }
        with recording_scope(evidence, request_id, request["role"]):
            answer["result"] = services.role(role).call(
                request["payload"], operation="generate", **options
            )
    except Exception as exc:
        answer["error"] = f"{type(exc).__name__}: {exc}"

    answer["evidence"] = evidence.events
    write_message(path.with_name(request_id + ".response.json"), answer)


def serve_exchange(config, *, registry=None, cancelled=lambda: False):
    """Poll the exchange directory until cancellation, timeout, or the request limit.

    The returned count includes error responses. Requests claimed by another worker
    or cancelled before claim do not count toward the limit.
    """
    definitions, bindings, role = _resolve_services(config)
    timeout, max_requests = _worker_limits(config)
    directory = Path(config["directory"])
    directory.mkdir(parents=True, exist_ok=True)

    deadline = time.monotonic() + timeout
    processed = 0
    with ServiceRuntime(definitions, bindings, registry or builtin_registry()) as services:
        while processed < max_requests and time.monotonic() < deadline and not cancelled():
            for path, request_id in _claim_requests(directory):
                _respond(path, request_id, services, role, deadline, cancelled)
                processed += 1
                if processed >= max_requests or cancelled() or time.monotonic() >= deadline:
                    break
            time.sleep(0.05)

    return {"requests": processed}


def run_from_options(args):
    return serve_exchange(load_mapping(args.config))
