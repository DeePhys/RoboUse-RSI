"""Tool-free structured Responses inference for native model-backed roles.

Uses Spotter's Responses text extraction and the existing RoboUse-RSI HTTP/SSE
transport. Context selection remains with the caller; this adapter does not
silently retain a separate conversation or add benchmark-specific instructions.
"""

import json
import math
import os
from pathlib import Path

from robouse_rsi.core.model_input import GenerationInput
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import endpoint, settings
from robouse_rsi.integrations.providers.responses_http import send_request
from robouse_rsi.integrations.providers.responses_judge import text_of
from robouse_rsi.integrations.providers.strict_schema import decode_strict, strict_schema
from robouse_rsi.integrations.providers.structured_chat import image_data_url


class StructuredResponsesAdapter(BaseAdapter):
    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(
            spec,
            {"endpoint", "model", "api_key_env", "timeout", "network_mode", "use_json_schema"},
            {"endpoint", "model"},
        )
        self.url = endpoint(self.config["endpoint"])
        if self.config.get("network_mode", "system") not in ("system", "direct"):
            raise ValueError("network_mode must be system or direct")
        self.api_key = None

    def start(self):
        name = self.config.get("api_key_env", "OPENAI_API_KEY")
        self.api_key = os.environ.get(name)
        if not self.api_key:
            raise ValueError(f"Missing credential environment variable: {name}")

    def call(self, operation, payload: GenerationInput, options, context):
        import jsonschema

        if set(options) - {"directory", "effort", "timeout", "max_output_tokens"}:
            raise ValueError("Unknown structured Responses options")
        if not self.api_key:
            raise RuntimeError("Structured Responses service has not started")
        effort = options.get("effort", "medium")
        if effort not in ("low", "medium", "high", "xhigh"):
            raise ValueError("Invalid reasoning effort")
        timeout = float(options.get("timeout", self.config.get("timeout", 120)))
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if "max_output_tokens" in options and (
            type(options["max_output_tokens"]) is not int or options["max_output_tokens"] <= 0
        ):
            raise ValueError("max_output_tokens must be a positive integer")
        schema = payload["schema"]
        jsonschema.Draft202012Validator.check_schema(schema)
        content = [
            {
                "type": "input_text",
                "text": payload["prompt"]
                + "\nReturn JSON matching this schema: "
                + json.dumps(schema),
            },
            *(
                {"type": "input_image", "image_url": image_data_url(source)}
                for source in payload.get("images", [])
            ),
        ]
        body = {
            "model": self.config["model"],
            "reasoning": {"effort": effort},
            "store": False,
            "input": [{"role": "user", "content": content}],
        }
        if "max_output_tokens" in options:
            body["max_output_tokens"] = options["max_output_tokens"]
        if self.config.get("use_json_schema", True):
            body["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": "decision",
                    "strict": True,
                    "schema": strict_schema(schema),
                }
            }
        envelope = send_request(
            body,
            endpoint=self.url,
            api_key=self.api_key,
            network_mode=self.config.get("network_mode", "system"),
            timeout_s=timeout,
        )
        if envelope.get("status") != "completed" or envelope.get("error"):
            raise RuntimeError("Structured Responses inference did not complete")
        for item in envelope.get("output", []):
            if item.get("type") not in ("reasoning", "message"):
                raise RuntimeError("Tool activity is prohibited in structured inference")
            if item.get("type") == "message":
                if item.get("role", "assistant") != "assistant":
                    raise RuntimeError("Structured Responses returned a non-assistant message")
                if any(part.get("type") == "refusal" for part in item.get("content", [])):
                    raise RuntimeError("Structured Responses inference was refused")
        result = json.loads(text_of(envelope))
        json.dumps(result, allow_nan=False)
        if self.config.get("use_json_schema", True):
            result = decode_strict(result, schema)
        jsonschema.validate(result, schema)
        if options.get("directory"):
            directory = Path(options["directory"])
            directory.mkdir(parents=True, exist_ok=False)
            (directory / "prompt.txt").write_text(payload["prompt"], encoding="utf-8")
            (directory / "output.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (directory / "call.json").write_text(
                json.dumps(
                    {
                        "role": context.role,
                        "request_id": context.request_id,
                        "response_id": envelope.get("id"),
                        "model": self.config["model"],
                        "images": [str(source) for source in payload.get("images", [])],
                        "effort": effort,
                        "usage": envelope.get("usage"),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        return result

    def close(self):
        self.api_key = None
