"""Native role contracts for local Qwen and Spotter's Responses judge channel."""

import json
from types import SimpleNamespace

import pytest

from robouse_rsi.core.services import CallContext, RoleBinding, ServiceSpec
from robouse_rsi.evaluation.detection.window_review import SCREEN_SCHEMA
from robouse_rsi.integrations.providers import structured_responses
from robouse_rsi.integrations.providers.structured_chat import StructuredChatAdapter
from robouse_rsi.orchestration.agents import StructuredAgent
from robouse_rsi.orchestration.recovery.planning.window_review import JUDGE_SCHEMA
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry


def completed(value):
    return {
        "id": "response-test",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": json.dumps(value)}],
            }
        ],
        "usage": {"input_tokens": 31, "output_tokens": 17},
    }


def responses_service(monkeypatch, envelope):
    monkeypatch.setenv("SPOTTER_TEST_KEY", "test-credential")
    calls = []

    def send(body, **kwargs):
        calls.append((body, kwargs))
        return envelope

    monkeypatch.setattr(structured_responses, "send_request", send)
    adapter = structured_responses.StructuredResponsesAdapter(
        ServiceSpec(
            "structured_responses",
            {
                "endpoint": "https://example.test/v1/responses",
                "model": "gpt-test",
                "api_key_env": "SPOTTER_TEST_KEY",
                "network_mode": "direct",
            },
        )
    )
    adapter.start()
    return adapter, calls


def test_native_qwen_screen_and_responses_judge_use_existing_role_contract(monkeypatch, tmp_path):
    import requests

    monkeypatch.setenv("SPOTTER_TEST_KEY", "test-credential")
    chat_calls, response_calls = [], []

    def post(url, **kwargs):
        chat_calls.append(kwargs["json"])
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"risk": 8, "reason": "lost grasp"}'},
                    }
                ]
            },
        )

    verdict = {"verdict": "continue", "reason": "still progressing", "plan": []}

    def send(body, **kwargs):
        response_calls.append((body, kwargs))
        return completed(verdict)

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(structured_responses, "send_request", send)
    services = {
        "qwen": ServiceSpec(
            "structured_chat",
            {
                "endpoint": "http://localhost:8301/v1/chat/completions",
                "model": "qwen-test",
                "enable_thinking": False,
            },
        ),
        "gpt": ServiceSpec(
            "structured_responses",
            {
                "endpoint": "https://example.test/v1/responses",
                "model": "gpt-test",
                "api_key_env": "SPOTTER_TEST_KEY",
            },
        ),
    }
    bindings = {
        "screen": RoleBinding("qwen", ("generate",), {"max_tokens": 3000}),
        "judge": RoleBinding("gpt", ("generate",), {"effort": "high"}),
    }
    image = tmp_path / "frame.png"
    image.write_bytes(b"example image")
    images = ["data:image/jpeg;base64,aA==", str(image)]
    with ServiceRuntime(services, bindings, builtin_registry()) as runtime:
        assert not chat_calls and not response_calls
        screen = StructuredAgent(runtime.role("screen"))
        judge = StructuredAgent(runtime.role("judge"))
        assert (
            screen.decide({"prompt": "screen", "images": images, "schema": SCREEN_SCHEMA}).result[
                "risk"
            ]
            == 8
        )
        assert (
            judge.decide(
                {"prompt": "judge", "images": images, "schema": JUDGE_SCHEMA},
                directory=tmp_path / "call",
            ).result
            == verdict
        )
    assert chat_calls[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert chat_calls[0]["max_tokens"] == 3000
    request, connection = response_calls[0]
    assert request["reasoning"] == {"effort": "high"}
    assert request["text"]["format"]["strict"] is True
    assert request["store"] is False and "previous_response_id" not in request
    content = request["input"][0]["content"]
    assert content[1]["image_url"] == images[0]
    assert content[2]["image_url"].startswith("data:image/png;base64,")
    assert connection["api_key"] == "test-credential"
    artifact = (tmp_path / "call" / "call.json").read_text()
    assert "test-credential" not in artifact
    assert json.loads(artifact)["usage"]["input_tokens"] == 31
    assert json.loads(artifact)["images"] == images


@pytest.mark.parametrize(
    "envelope",
    [
        {**completed({"risk": 8, "reason": "x"}), "status": "incomplete"},
        {**completed({"risk": 8, "reason": "x"}), "error": {"code": "failed"}},
        {"status": "completed", "output": [{"type": "function_call", "name": "shell"}]},
        {
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "refusal"}]}],
        },
        completed({"risk": 99, "reason": "invalid"}),
        completed({"risk": 8}),
        completed({"risk": 8, "reason": "x", "unexpected": True}),
    ],
)
def test_responses_rejects_incomplete_refused_tool_and_invalid_results(monkeypatch, envelope):
    adapter, _ = responses_service(monkeypatch, envelope)
    with pytest.raises(Exception):
        adapter.call(
            "generate",
            {"prompt": "screen", "images": [], "schema": SCREEN_SCHEMA},
            {},
            CallContext("screen", "session", "request"),
        )


def test_responses_optional_schema_fields_and_explicit_context_are_preserved(monkeypatch):
    adapter, calls = responses_service(monkeypatch, completed({"required": "x", "optional": None}))
    payload = {
        "prompt": "first",
        "images": [],
        "schema": {
            "type": "object",
            "properties": {"required": {"type": "string"}, "optional": {"type": "integer"}},
            "required": ["required"],
            "additionalProperties": False,
        },
    }
    for prompt in ("first", "second"):
        payload["prompt"] = prompt
        assert adapter.call(
            "generate", payload, {"max_output_tokens": 100}, CallContext("judge", "s", "r")
        ) == {"required": "x"}
    assert calls[1][0]["input"][0]["content"][0]["text"].startswith("second")
    assert len(calls[1][0]["input"]) == 1
    assert calls[1][1]["network_mode"] == "direct"
    assert calls[1][0]["max_output_tokens"] == 100
    adapter.close()
    assert adapter.api_key is None


def test_responses_missing_credential_fails_before_transport(monkeypatch):
    monkeypatch.delenv("SPOTTER_TEST_KEY", raising=False)
    adapter = builtin_registry().create(
        ServiceSpec(
            "structured_responses",
            {
                "endpoint": "https://example.test/v1/responses",
                "model": "gpt-test",
                "api_key_env": "SPOTTER_TEST_KEY",
            },
        )
    )
    with pytest.raises(ValueError, match="SPOTTER_TEST_KEY"):
        adapter.start()


def test_qwen_rejects_string_thinking_flag():
    with pytest.raises(ValueError, match="boolean"):
        StructuredChatAdapter(
            ServiceSpec(
                "structured_chat",
                {
                    "endpoint": "http://localhost/v1/chat/completions",
                    "model": "qwen-test",
                    "enable_thinking": "false",
                },
            )
        )
