"""Structured multimodal inference via a chat-compatible model endpoint (e.g. Qwen)."""

import base64
import json
import mimetypes
import os
from pathlib import Path

from robouse_rsi.core.model_input import GenerationInput
from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import endpoint, settings
from robouse_rsi.integrations.providers.strict_schema import decode_strict, strict_schema


def image_data_url(source):
    """Encode the shared GenerationInput image contract without changing order."""
    source = str(source)
    if source.startswith("data:image/"):
        return source
    path = Path(source)
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


class StructuredChatAdapter(BaseAdapter):
    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(
            spec,
            {"endpoint", "model", "api_key_env", "timeout", "use_json_schema", "enable_thinking"},
            {"endpoint", "model"},
        )
        self.url = endpoint(self.config["endpoint"]).rstrip("/")
        self.headers = {}
        if "enable_thinking" in self.config and type(self.config["enable_thinking"]) is not bool:
            raise ValueError("enable_thinking must be a boolean")

    def start(self):
        key = self.config.get("api_key_env")
        if key:
            value = os.environ.get(key)
            if not value:
                raise ValueError(f"Missing credential environment variable: {key}")
            self.headers["Authorization"] = "Bearer " + value

    def call(self, operation, payload: GenerationInput, options, context):
        import jsonschema
        import requests

        if set(options) - {"directory", "timeout", "temperature", "max_tokens", "enable_thinking"}:
            raise ValueError("Unknown structured chat options")
        thinking = options.get("enable_thinking", self.config.get("enable_thinking"))
        if thinking is not None and type(thinking) is not bool:
            raise ValueError("enable_thinking must be a boolean")
        schema = payload["schema"]
        jsonschema.Draft202012Validator.check_schema(schema)
        content = [
            {
                "type": "text",
                "text": payload["prompt"]
                + "\nReturn JSON matching this schema: "
                + json.dumps(schema),
            }
        ]
        for source in payload.get("images", []):
            content.append({"type": "image_url", "image_url": {"url": image_data_url(source)}})
        body = {
            "model": self.config["model"],
            "messages": [{"role": "user", "content": content}],
            **{k: v for k, v in options.items() if k in {"temperature", "max_tokens"}},
        }
        if thinking is not None:
            # The original Spotter paper setting disables Qwen thinking in all roles.
            body["chat_template_kwargs"] = {"enable_thinking": thinking}
        if self.config.get("use_json_schema", True):
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "decision",
                    "strict": True,
                    "schema": strict_schema(schema),
                },
            }
        record_evidence("llm", "request.submitted", body=body, visibility="public_http_body")
        response = requests.post(
            self.url,
            json=body,
            headers=self.headers,
            timeout=float(options.get("timeout", self.config.get("timeout", 120))),
        )
        response.raise_for_status()
        envelope = response.json()
        record_evidence("llm", "response.received", body=envelope, usage=envelope.get("usage"))
        choice = envelope["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise RuntimeError("Structured model response did not finish normally")
        result = json.loads(choice["message"]["content"])
        json.dumps(result, allow_nan=False)
        if self.config.get("use_json_schema", True):
            result = decode_strict(result, schema)
        jsonschema.validate(result, schema)
        if options.get("directory"):
            directory = Path(options["directory"])
            directory.mkdir(parents=True, exist_ok=False)
            (directory / "prompt.txt").write_text(payload["prompt"])
            (directory / "output.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
            (directory / "call.json").write_text(
                json.dumps(
                    {
                        "role": context.role,
                        "model": self.config["model"],
                        "images": [str(source) for source in payload.get("images", [])],
                        "usage": envelope.get("usage"),
                        "request_id": context.request_id,
                    },
                    indent=2,
                )
            )
        return result

    def close(self):
        self.headers.clear()
