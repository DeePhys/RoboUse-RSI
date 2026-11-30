# Adapted from RoboICL (MIT); see licenses/RoboICL-MIT.txt.
"""Run-scoped reservation and settlement around one model transport request."""

import json
import os
import time
import uuid
from pathlib import Path

from robouse_rsi.integrations.providers.responses_http import send_request
from robouse_rsi.integrations.providers.responses_protocol import RESPONSES


class BudgetExceeded(RuntimeError):
    """The run cannot safely issue or accept another model request."""


def request(self, payload):
    payload = dict(payload)
    # RESPONSES is also the compatibility default for narrowly constructed
    # offline fixtures that bypass __init__.
    api_mode = getattr(self, "api_mode", RESPONSES)
    if os.environ.get("ASTRA_STREAM", "0") == "1":
        payload["stream"] = True
    metrics = self.payload_metrics(payload)
    reserve = metrics["reserved_tokens"]
    if (
        self.budget_poisoned
        or (self.max_requests is not None and self.request_count >= self.max_requests)
        or self._time_limit_reached()
        or (
            self.max_total_tokens is not None
            and self.reported_tokens + self.pending_reserved_tokens + reserve
            > self.max_total_tokens
        )
    ):
        raise BudgetExceeded("Run-scoped smoke budget exhausted; no request sent")
    self.request_count += 1
    self.reserved_tokens += reserve
    self.pending_reserved_tokens += reserve
    self._log(
        "budget.jsonl",
        {
            "event": "reserved",
            "request": self.request_count,
            **metrics,
            "cumulative_reserved_tokens": self.reserved_tokens,
        },
    )
    remaining = getattr(self, "request_timeout_s", 120)
    if self.max_seconds is not None:
        run_remaining = self.max_seconds - (time.monotonic() - self.started)
        remaining = run_remaining if remaining is None else min(remaining, run_remaining)
    remaining = max(1, remaining) if remaining is not None else None

    def record(event, fields):
        filename = "requests.jsonl" if event == "request" else "http_transport.jsonl"
        self._log(filename, {"request": self.request_count, **fields})

    def invoke():
        return send_request(
            payload,
            endpoint=self.endpoint,
            api_key=self.api_key,
            api_mode=api_mode,
            network_mode=os.environ.get("ASTRA_NETWORK_MODE", "system"),
            timeout_s=remaining,
            on_event=record,
        )

    try:
        recorder = self._recording() if hasattr(self, "_recording") else None
        response = (
            recorder.call(
                "llm",
                "generate",
                invoke,
                payload,
                role="planner",
                metadata={"model": getattr(self, "model_name", None)},
            )
            if recorder is not None
            else invoke()
        )
    except BaseException as error:
        self.budget_poisoned = True
        self._log(
            "budget.jsonl",
            {
                "event": "attempt_failed",
                "type": type(error).__name__,
                "retryable": bool(getattr(error, "retryable", False)),
                "error_code": getattr(error, "error_code", None),
                "recovery": getattr(error, "recovery", None),
                "max_attempts": getattr(error, "max_attempts", None),
            },
        )
        raise
    try:
        usage = response.get("usage") or {}
        values = [usage.get("input_tokens"), usage.get("output_tokens")]
        if any(type(n) is not int or n < 0 for n in values):
            raise ValueError("Missing/invalid provider usage")
        self.reported_tokens += sum(values)
        # A completed request is settled at provider-reported usage. Keep the
        # cumulative estimate for audit, but do not charge unused reservations.
        # Unknown/failed requests never reach this line and remain fail-closed.
        self.pending_reserved_tokens -= reserve
        self._log(
            "budget.jsonl",
            {
                "event": "response",
                "request": self.request_count,
                "usage": usage,
                "cumulative_reported_tokens": self.reported_tokens,
                "pending_reserved_tokens": self.pending_reserved_tokens,
                "released_reservation_tokens": reserve,
            },
        )
        if response.get("error") or (
            self.max_total_tokens is not None and self.reported_tokens > self.max_total_tokens
        ):
            raise BudgetExceeded("Provider error or reported usage exceeds smoke budget")
        return response
    except Exception as exc:
        self.budget_poisoned = True
        self._log(
            "budget.jsonl",
            {
                "event": "stopped",
                "type": type(exc).__name__,
                "classification": "usage_validation_or_budget",
                "retry": False,
            },
        )
        raise BudgetExceeded("Usage validation/budget check failed; no action dispatched") from None


def codex_request(self, payload):
    reserve = self.payload_metrics(payload)["reserved_tokens"]
    if (
        self.budget_poisoned
        or self._time_limit_reached()
        or self.max_total_tokens is not None
        and self.reported_tokens + self.pending_reserved_tokens + reserve > self.max_total_tokens
    ):
        raise BudgetExceeded("Codex trial time/budget exhausted")
    if self.max_requests is not None and self.request_count >= self.max_requests:
        raise BudgetExceeded("Codex trial request limit exhausted")
    self.request_count += 1
    self.pending_reserved_tokens += reserve
    self.reserved_tokens += reserve
    directory = (
        (
            self._recording().workspace
            if hasattr(self, "_recording")
            else Path(os.environ["ASTRA_LOG_DIR"])
        )
        / "codex"
        / f"request-{self.request_count:04d}-{uuid.uuid4().hex[:8]}"
    )
    directory.mkdir(parents=True)
    if not hasattr(self, "_service_runtime"):
        from robouse_rsi.runtime.services import (
            RoleBinding,
            ServiceRuntime,
            ServiceSpec,
            builtin_registry,
        )

        self._service_runtime = ServiceRuntime(
            {
                "codex": ServiceSpec(
                    "codex_actions",
                    {
                        "binary": os.environ.get("ROBOUSE_RSI_CODEX_BIN", "codex"),
                        "model": os.environ.get("ROBOUSE_RSI_CODEX_MODEL", "gpt-6-astra"),
                    },
                )
            },
            {
                "planner": RoleBinding(
                    "codex",
                    ("generate",),
                    {
                        "effort": self.effort,
                        "timeout": self.request_timeout_s,
                    },
                )
            },
            builtin_registry(),
        )
        self._service_runtime.recorder = self._recording() if hasattr(self, "_recording") else None
        self._planner_service = self._service_runtime.role("planner")
        import atexit

        atexit.register(self._service_runtime.close)
    started = time.monotonic()
    self._log(
        "codex_transport.jsonl",
        {
            "event": "started",
            "request": self.request_count,
            "directory": str(directory),
            "reasoning_effort": self.effort,
            "service": "codex",
            "role": "planner",
        },
    )
    try:
        response = self._planner_service.call(payload, directory=str(directory))
    except BaseException:
        self.budget_poisoned = True
        raise
    result = json.loads(response["output"][0]["arguments"])
    usage = dict(response["usage"])
    usage["cached_input_tokens"] = usage.pop("input_tokens_details")["cached_tokens"]
    self.reported_tokens += usage["input_tokens"] + usage["output_tokens"]
    self.pending_reserved_tokens -= reserve
    if self.max_total_tokens is not None and self.reported_tokens > self.max_total_tokens:
        raise BudgetExceeded("Codex usage limit exceeded")
    self._log(
        "codex_transport.jsonl",
        {
            "event": "completed",
            "request": self.request_count,
            "elapsed_s": time.monotonic() - started,
            "usage": usage,
            "action": result,
        },
    )
    return response


def bound_request(agent, payload, planner):
    """Call an injected planner role with the same fail-closed usage budget."""
    reserve = agent.payload_metrics(payload)["reserved_tokens"]
    if (
        agent.budget_poisoned
        or agent._time_limit_reached()
        or agent.max_requests is not None
        and agent.request_count >= agent.max_requests
        or agent.max_total_tokens is not None
        and agent.reported_tokens + agent.pending_reserved_tokens + reserve > agent.max_total_tokens
    ):
        raise BudgetExceeded("Planner request budget exhausted")
    agent.request_count += 1
    agent.pending_reserved_tokens += reserve
    agent.reserved_tokens += reserve
    try:
        response = planner.call(payload)
        usage = response.get("usage") or {}
        values = [usage.get("input_tokens"), usage.get("output_tokens")]
        if any(type(n) is not int or n < 0 for n in values):
            raise BudgetExceeded("Planner returned invalid usage")
        agent.reported_tokens += sum(values)
        agent.pending_reserved_tokens -= reserve
        if agent.max_total_tokens is not None and agent.reported_tokens > agent.max_total_tokens:
            raise BudgetExceeded("Planner usage exceeded budget")
        return response
    except BaseException:
        agent.budget_poisoned = True
        raise
