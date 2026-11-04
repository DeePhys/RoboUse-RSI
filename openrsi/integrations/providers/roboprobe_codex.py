"""Bridge RoboProbe decisions to the existing signed-in Codex JSON service.

Each bounded invocation receives the policy's full retained history. Codex has
no robot or filesystem tools; the normal RoboProbe runtime executes the single
validated decision and supplies feedback on the next invocation.
"""

from __future__ import annotations

import json
import math
import tempfile
import uuid
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

from openrsi.config.roboprobe import client_config_from_env
from openrsi.core.roboprobe import InfrastructureFailure
from openrsi.core.services import CallContext, ServiceSpec
from openrsi.integrations.providers.roboprobe_responses import chat_messages_to_responses_input


def _argument_schema(schema: dict) -> dict:
    """Encode open-ended target maps as key/value rows for strict JSON output."""
    node = deepcopy(schema)
    additional = node.get("additionalProperties")
    if isinstance(additional, dict):
        if node.get("properties"):
            raise ValueError("Mixed fixed and open-ended tool properties are unsupported")
        return {
            "type": "array",
            "description": node.get("description", "")
            + " Encode the original object as unique key/value entries; omit unchanged dimensions.",
            "items": {
                "type": "object",
                "properties": {"key": {"type": "string"}, "value": _argument_schema(additional)},
                "required": ["key", "value"],
                "additionalProperties": False,
            },
        }
    if "properties" in node:
        node["properties"] = {
            key: _argument_schema(value) for key, value in node["properties"].items()
        }
    if isinstance(node.get("items"), dict):
        node["items"] = _argument_schema(node["items"])
    for keyword in ("anyOf", "oneOf"):
        if keyword in node:
            node[keyword] = [_argument_schema(value) for value in node[keyword]]
    return node


def _restore_arguments(value: Any, schema: dict) -> Any:
    additional = schema.get("additionalProperties")
    if isinstance(additional, dict):
        restored = {}
        for item in value:
            key = item["key"]
            if key in restored:
                raise ValueError("Duplicate target names in Codex output")
            restored[key] = _restore_arguments(item["value"], additional)
        return restored
    if isinstance(value, dict):
        return {
            key: _restore_arguments(item, schema.get("properties", {}).get(key, {}))
            for key, item in value.items()
        }
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        return [_restore_arguments(item, schema["items"]) for item in value]
    return value


def _decision_input(messages: list[dict], tools: list[dict]) -> dict:
    branches = []
    names: set[str] = set()
    for tool in tools:
        function = tool.get("function", {})
        name = function.get("name")
        if tool.get("type") != "function" or not isinstance(name, str) or name in names:
            raise ValueError("Codex RoboProbe requires uniquely named function tools")
        names.add(name)
        branches.append(
            {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": [name]},
                    "arguments": _argument_schema(function["parameters"]),
                },
                "required": ["name", "arguments"],
                "additionalProperties": False,
            }
        )
    if not branches:
        raise ValueError("Codex RoboProbe requires at least one decision tool")
    images: list[str] = []

    def convert(value):
        if isinstance(value, dict):
            if value.get("type") == "input_image":
                url = value["image_url"]
                if not url.startswith("data:image/") or ";base64," not in url:
                    raise ValueError("Only inline observation images are supported")
                images.append(url)
                return {
                    "type": "image_attachment",
                    "attachment_index": len(images),
                    "original_detail": value.get("detail"),
                }
            return {key: convert(item) for key, item in value.items()}
        if isinstance(value, list):
            return [convert(item) for item in value]
        return value

    context = convert(
        {
            "messages": chat_messages_to_responses_input(messages),
            "tools": tools,
        }
    )
    return {
        "schema": {
            "type": "object",
            "properties": {"decision": {"anyOf": branches}},
            "required": ["decision"],
            "additionalProperties": False,
        },
        "images": images,
        "prompt": (
            "You are RoboProbe's decision policy for a simulated robot. "
            "Follow the system instructions, task, observations and available function "
            "contracts in the chronological conversation below. Select exactly one "
            "function and return its name and arguments inside the decision object. "
            "In the output schema, open-ended target objects are represented as arrays "
            "of unique {key, value} entries; the host restores the original object. "
            "The host executes this decision; do not execute it yourself. "
            "Images are attached in attachment_index order, including retained history. "
            "Match each image to its place in the conversation; earlier observations "
            "are not the current state. Preserve omitted optional arguments when no "
            "change is intended.\n" + json.dumps(context, ensure_ascii=False)
        ),
    }


class CodexAgentClient:
    """Chat-shaped RoboProbe client backed by CodexStructuredAdapter."""

    def __init__(self, *, config: Mapping[str, Any], env: Mapping[str, str]) -> None:
        from openrsi.integrations.providers.codex_structured import CodexStructuredAdapter

        self.model = str(config["model"])
        self.reasoning_effort = str(config["reasoning_effort"])
        if self.reasoning_effort not in {"low", "medium", "high", "xhigh"}:
            raise InfrastructureFailure("Codex reasoning effort must be low, medium, high or xhigh")
        self.timeout_s = float(config["timeout_s"])
        if not math.isfinite(self.timeout_s) or self.timeout_s <= 0:
            raise InfrastructureFailure("Codex timeout must be finite and positive")
        if config["hard_timeout_s"]:
            self.timeout_s = min(self.timeout_s, float(config["hard_timeout_s"]))
        configured_dir = env.get("L3_INSPECT_CODEX_DIR")
        if configured_dir:
            self.directory = Path(configured_dir).expanduser().resolve()
        elif env.get("L3_INSPECT_TRACE_DIR"):
            self.directory = (
                Path(env["L3_INSPECT_TRACE_DIR"]).expanduser()
                / env.get("ROBODOJO_RUN_ID", "l3-inspect")
                / "codex"
            ).resolve()
        else:
            self.directory = Path(tempfile.mkdtemp(prefix="openrsi-roboprobe-codex-"))
        self.adapter = CodexStructuredAdapter(
            ServiceSpec(
                "codex_structured",
                {
                    "model": self.model,
                    "binary": env.get("L3_INSPECT_CODEX_BINARY") or "codex",
                },
            )
        )
        try:
            self.adapter.start()
        except Exception as error:
            raise InfrastructureFailure(
                f"Codex planner could not start: {type(error).__name__}"
            ) from None
        self.reset_session(None)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> CodexAgentClient:
        config = client_config_from_env(env)
        if config["transport"] != "codex":
            raise InfrastructureFailure("Codex client requires L3_INSPECT_TRANSPORT=codex")
        return cls(config=config, env=env)

    def reset_session(self, session_id: str | None) -> None:
        self.session_id = session_id or uuid.uuid4().hex
        self.calls = 0

    def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        self.calls += 1
        request_id = f"call-{self.calls:04d}"
        directory = self.directory / self.session_id / request_id
        try:
            payload = _decision_input(messages, tools)
            result = self.adapter.call(
                "generate",
                payload,
                {
                    "directory": str(directory),
                    "effort": self.reasoning_effort,
                    "timeout": self.timeout_s,
                },
                CallContext("roboprobe_planner", self.session_id, request_id),
            )
            # The shared adapter validates the schema and rejects unmeasured usage.
            # Read its evidence, rather than estimating tokens from prompt length.
            call = json.loads((directory / "call.json").read_text())
            usage = call["usage"]
            records = [
                json.loads(line)
                for line in (directory / "events.jsonl").read_text().splitlines()
                if line.strip()
            ]
            thread_ids = [r["thread_id"] for r in records if r.get("type") == "thread.started"]
            reported_models = [r["model"] for r in records if isinstance(r.get("model"), str)]
            reported_model = reported_models[-1] if reported_models else None
            decision = result["decision"]
            function = next(
                tool["function"] for tool in tools if tool["function"]["name"] == decision["name"]
            )
            arguments = _restore_arguments(decision["arguments"], function["parameters"])
            import jsonschema

            jsonschema.validate(arguments, function["parameters"])
            response = {
                "id": "codex-" + uuid.uuid4().hex,
                "model": reported_model or self.model,
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call-" + uuid.uuid4().hex,
                                    "type": "function",
                                    "function": {
                                        "name": decision["name"],
                                        "arguments": json.dumps(arguments),
                                    },
                                }
                            ],
                        },
                    }
                ],
                "usage": {
                    "prompt_tokens": usage["input_tokens"],
                    "completion_tokens": usage["output_tokens"],
                    "total_tokens": usage["input_tokens"] + usage["output_tokens"],
                    "prompt_tokens_details": {"cached_tokens": usage.get("cached_input_tokens", 0)},
                },
                "codex": {
                    "transport": "codex_structured",
                    "requested_model": self.model,
                    "reported_model": reported_model,
                    "model_source": "event" if reported_model else "requested",
                    "effort": self.reasoning_effort,
                    "logical_session_id": self.session_id,
                    "thread_id": thread_ids[-1] if thread_ids else None,
                    "evidence_dir": str(directory),
                    "usage": usage,
                },
            }
            (directory / "roboprobe-response.json").write_text(json.dumps(response, indent=2))
            return response
        except Exception as error:
            raise InfrastructureFailure(
                f"Codex planner failed ({type(error).__name__}); see {directory}",
                retryable=False,
            ) from None


def planner_client_from_env(env: Mapping[str, str]):
    """Keep HTTP as the default; explicitly opt into the local Codex service."""
    config = client_config_from_env(env)
    if config["transport"] == "codex":
        return CodexAgentClient(config=config, env=env)
    from openrsi.integrations.providers.roboprobe import AzureAgentClient

    return AzureAgentClient.from_env(env)
