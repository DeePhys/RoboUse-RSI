"""Decision model for a Python-cell session, including provider-specific recording."""

import json
import os
import time

from robouse_rsi.core.recording import current_sink, record_evidence
from robouse_rsi.execution.tools.robot_cell_schema import TOOLS
from robouse_rsi.integrations.providers.cell_gateway import (
    AnthropicGateway,
    Gateway,
    Reply,
    read_usage,
)


class CellDecisionModel:
    def __init__(self, config):
        self.config = config
        self.gateway = None
        self.post = None

    def start(self, output, log):
        s = self.config
        if s.model_transport == "codex":
            from robouse_rsi.execution.code.native.model import recorded_transport
            from robouse_rsi.integrations.providers.code_chat import codex_transport

            self.post = recorded_transport(
                None,
                codex_transport(
                    model=s.model, effort=s.reasoning_effort, directory=output / "codex"
                ),
                provider="codex",
            )
        else:
            factory = AnthropicGateway if s.api == "anthropic" else Gateway
            self.gateway = factory(
                s.endpoint(),
                os.environ.get(s.api_key_env, ""),
                s.model,
                reasoning_effort=s.reasoning_effort,
                max_tokens=s.max_tokens,
                request_timeout_s=s.request_timeout_seconds,
                stream=s.stream,
                log=log,
            )
            # Capture each actual HTTP attempt; the gateway still owns retries/stream assembly.
            post = self.gateway._post

            def recorded(payload, timeout):
                body = json.loads(payload)
                response = None
                from robouse_rsi.execution.code.native.model import ProviderResponse

                def invoke():
                    nonlocal response
                    record_evidence("llm", "request.submitted", body=body, transport=s.api)
                    response = post(payload, timeout)
                    status, data, problem = response
                    if status:
                        record_evidence(
                            "llm",
                            "response.received",
                            body=data,
                            status_code=status,
                            usage=data.get("usage") if isinstance(data, dict) else None,
                        )
                    if status != 200 or not isinstance(data, dict) or not data.get("choices"):
                        record_evidence("runtime", "provider.retry", status=status, problem=problem)
                        raise ProviderResponse(status, data)
                    return data

                sink = current_sink()
                try:
                    if sink:
                        sink.call(
                            "llm",
                            "generate",
                            invoke,
                            body,
                            role="planner",
                            metadata={"model": s.model, "transport": s.api},
                        )
                    else:
                        invoke()
                except ProviderResponse:
                    pass  # the gateway owns retries; the individual attempt is recorded failed
                return response

            self.gateway._post = recorded

    def ask(self, messages, *, deadline, stop):
        if self.gateway:
            return self.gateway.ask(messages, TOOLS, deadline=deadline, stop=stop)
        body = {"model": self.config.model, "messages": messages, "tools": TOOLS}
        _, response = self.post(
            "codex",
            body,
            min(self.config.request_timeout_seconds, max(1, deadline - time.monotonic())),
        )
        choice = response["choices"][0]
        msg = choice["message"]
        return Reply(
            msg.get("content") or "",
            msg.get("tool_calls") or [],
            choice.get("finish_reason"),
            read_usage(response.get("usage")),
            raw_message=msg,
        )

    def close(self):
        if self.gateway is not None:
            self.gateway.close()
