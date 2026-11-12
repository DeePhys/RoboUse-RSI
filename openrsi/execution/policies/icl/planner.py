"""Planner service binding and request usage accounting."""

import json
import os
import time
import uuid
from pathlib import Path


def codex_request(self, payload):
    from openrsi.execution.policies.icl.requests import BudgetExceeded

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
        from openrsi.runtime.services import (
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
                        "binary": os.environ.get("OPENRSI_CODEX_BIN", "codex"),
                        "model": os.environ.get("OPENRSI_CODEX_MODEL", "gpt-6-astra"),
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
    from openrsi.execution.policies.icl.requests import BudgetExceeded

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
