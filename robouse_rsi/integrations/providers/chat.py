import os

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import endpoint, settings


class ChatAdapter(BaseAdapter):
    """Stateless chat-completions transport; callers own prompts and memory."""

    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(
            spec, {"endpoint", "model", "api_key_env", "timeout"}, {"endpoint", "model"}
        )
        self.url = endpoint(self.config["endpoint"])
        self.url += "/chat/completions" if self.url.endswith("/v1") else "/v1/chat/completions"
        self.headers = {}

    def start(self):
        name = self.config.get("api_key_env")
        if name:
            key = os.environ.get(name)
            if not key:
                raise ValueError(f"missing credential environment variable: {name}")
            self.headers = {"Authorization": f"Bearer {key}"}

    def call(self, operation, payload, options, context):
        import requests

        if not isinstance(payload, list):
            raise TypeError("generate requires a list of chat messages")
        if set(options) & {"model", "messages", "stream"}:
            raise ValueError("model/messages/stream cannot be overridden by a role profile")
        body = {"model": self.config["model"], "messages": payload, **options}
        record_evidence("llm", "request.submitted", body=body, visibility="public_http_body")
        response = requests.post(
            self.url,
            json=body,
            headers=dict(self.headers),
            timeout=float(self.config.get("timeout", 120)),
        )
        response.raise_for_status()
        value = response.json()
        record_evidence("llm", "response.received", body=value, usage=value.get("usage"))
        return value

    def close(self):
        self.headers.clear()
