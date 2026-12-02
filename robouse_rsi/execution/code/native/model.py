"""Record only actual provider exchanges, preserving native usage and failures."""

from robouse_rsi.core.recording import current_sink, record_evidence
from robouse_rsi.integrations.providers.code_chat import httpx_transport


def recorded_transport(api_key, transport=None, *, provider="http"):
    if provider not in ("http", "codex"):
        raise ValueError("Unknown provider")
    if provider == "codex" and transport is None:
        raise ValueError("Codex transport must be explicitly injected")
    post = transport or httpx_transport(api_key)

    def call(url, body, timeout):
        sink = current_sink()
        status = None

        def invoke():
            nonlocal status
            if provider == "http":
                record_evidence("llm", "request.submitted", body=body, transport="chat_completions")
            status, response = post(url, body, timeout)
            if provider == "http":
                record_evidence(
                    "llm",
                    "response.received",
                    body=response,
                    status_code=status,
                    usage=response.get("usage") if isinstance(response, dict) else None,
                )
            if status != 200 or not isinstance(response, dict) or not response.get("choices"):
                raise ProviderResponse(status, response)
            return response

        try:
            response = (
                sink.call(
                    "llm",
                    "generate",
                    invoke,
                    body,
                    role="planner",
                    metadata={"model": body.get("model"), "transport": provider},
                )
                if sink
                else invoke()
            )
            return status, response
        except ProviderResponse as exc:
            return exc.status, exc.response

    return call


class ProviderResponse(RuntimeError):
    def __init__(self, status, response):
        super().__init__(f"Model provider returned HTTP {status}")
        self.status, self.response = status, response
