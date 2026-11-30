"""Serve a shared-directory model exchange using the normal service registry."""

import json
import time
from pathlib import Path

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.services import parse_services
from robouse_rsi.core.recording import recording_scope
from robouse_rsi.integrations.transport.file_exchange import write_message
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry


class Evidence:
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


def serve_exchange(config, *, registry=None, cancelled=lambda: False):
    if set(config) - {"directory", "services", "bindings", "role", "timeout", "max_requests"}:
        raise ValueError("Unknown file relay worker configuration")
    definitions, bindings = parse_services(config["services"], config["bindings"])
    role = config.get("role", "model")
    if role not in bindings or "generate" not in bindings[role].operations:
        raise ValueError("File relay worker needs a generate role")
    if any(s.adapter == "file_relay" for s in definitions.values()):
        raise ValueError("A file relay worker cannot forward to another file relay")
    timeout, maximum = config.get("timeout", 600), config.get("max_requests", 16)
    if type(timeout) not in (int, float) or not 0 < timeout <= 86400:
        raise ValueError("Worker timeout must be in (0,86400]")
    if type(maximum) is not int or maximum < 1:
        raise ValueError("max_requests must be positive")
    root = Path(config["directory"])
    root.mkdir(parents=True, exist_ok=True)
    end, count = time.monotonic() + timeout, 0
    with ServiceRuntime(definitions, bindings, registry or builtin_registry()) as services:
        while count < maximum and time.monotonic() < end and not cancelled():
            for path in sorted(root.glob("session-*/call-*.request.json")):
                stem = path.name.removesuffix(".request.json")
                response = path.with_name(stem + ".response.json")
                cancel = path.with_name(stem + ".cancel")
                if response.exists() or cancel.exists():
                    continue
                try:
                    path.with_name(stem + ".claim").touch(exist_ok=False)
                except FileExistsError:
                    continue
                evidence = Evidence(path.parent)
                answer = {"id": stem}
                try:
                    request = json.loads(path.read_text())
                    if request["id"] != stem:
                        raise ValueError("Mismatched request id")
                    remaining = min(request["deadline"] - time.time(), end - time.monotonic())
                    if remaining <= 0 or cancelled():
                        raise TimeoutError("Request expired before dispatch")
                    options = {
                        **request.get("options", {}),
                        "timeout": remaining,
                        "directory": str(path.with_name(stem + ".provider")),
                    }
                    with recording_scope(evidence, stem, request["role"]):
                        answer["result"] = services.role(role).call(
                            request["payload"], operation="generate", **options
                        )
                except Exception as exc:
                    answer["error"] = f"{type(exc).__name__}: {exc}"
                answer["evidence"] = evidence.events
                write_message(response, answer)
                count += 1
                if count >= maximum or cancelled() or time.monotonic() >= end:
                    break
            time.sleep(0.05)
    return {"requests": count}


def run_from_options(args):
    return serve_exchange(load_mapping(args.config))
