import os

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import endpoint, settings


class JudgeAdapter(BaseAdapter):
    """Existing script-backed judge client with role/session-scoped continuation."""

    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(
            spec,
            {"engine", "model", "effort", "timeout", "retries", "api_key_env", "endpoint", "proxy"},
        )
        if self.config.get("engine", "qwen") not in {"qwen", "api"}:
            raise ValueError("judge engine must be qwen or api")
        if self.config.get("engine", "qwen") == "qwen" and (
            self.config.get("api_key_env") or self.config.get("endpoint") or "proxy" in self.config
        ):
            raise ValueError(
                "Qwen judge uses QWEN_HOST/QWEN_PORTS; use chat_http for configured endpoints"
            )
        if self.config.get("endpoint"):
            endpoint(self.config["endpoint"])
        self.sessions = {}
        self.environment = {}

    def start(self):
        if self.config.get("endpoint"):
            self.environment["OPENAI_RESPONSES_URL"] = self.config["endpoint"]
        # The old script defaults to a local proxy; managed API connections use
        # an explicitly configured proxy, with direct access as the default.
        self.environment["OPENAI_PROXY"] = self.config.get("proxy", "")
        name = self.config.get("api_key_env")
        if name:
            value = os.environ.get(name)
            if not value:
                raise ValueError(f"missing credential environment variable: {name}")
            # Pass credentials in the child environment, never in argv.
            self.environment["OPENAI_API_KEY"] = value

    def call(self, operation, payload, options, context):
        from dataclasses import replace

        from robouse_rsi.integrations.providers.judge_contracts import SessionInput
        from robouse_rsi.integrations.providers.llm_client import LLMClient

        if not isinstance(payload, SessionInput) or payload.session_id is not None:
            raise ValueError(
                "judge payload must be SessionInput without session_id; use continue_session"
            )
        opts = dict(options)
        output = opts.pop("output")
        continuation = opts.pop("continue_session", False)
        think = opts.pop("think", False)
        if set(opts) - {"effort", "timeout", "retries"}:
            raise ValueError("unknown judge role options")
        key = (context.role, context.session)
        if continuation:
            payload = replace(payload, session_id=self.sessions.get(key))
        config = {
            k: v for k, v in self.config.items() if k not in {"api_key_env", "endpoint", "proxy"}
        }
        client = LLMClient(**{**config, **opts}, environment=self.environment)
        response = client.complete(payload, output=output, think=think)
        if response.get("session_id"):
            self.sessions[key] = response["session_id"]
        return response

    def close(self):
        self.sessions.clear()
        self.environment.clear()
