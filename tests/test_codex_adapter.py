"""Boundary tests for the experimental Codex transport."""

import base64
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import pytest

from robouse_rsi.core.services import CallContext, ServiceSpec
from robouse_rsi.integrations.providers import codex as adapter
from robouse_rsi.integrations.providers import codex_structured


class CodexAdapterTests(unittest.TestCase):
    def test_nested_image_order_preserves_history_mapping(self):
        def pic(data):
            return {
                "type": "input_image",
                "image_url": "data:image/png;base64," + base64.b64encode(data).decode(),
            }

        payload = {
            "input": [
                {"role": "user", "content": [pic(b"old")]},
                {"role": "user", "content": [pic(b"current")]},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            prompt, paths = adapter.prepare_prompt(payload, Path(tmp))
            self.assertEqual([p.read_bytes() for p in paths], [b"old", b"current"])
            self.assertLess(
                prompt.index('"attachment_index": 1'), prompt.index('"attachment_index": 2')
            )
            self.assertNotIn("base64,", prompt)

    def test_invalid_actions_fail_before_dispatch(self):
        schema = {"properties": {"actions": {"minItems": 1, "maxItems": 5}}}
        for rows in (
            [],
            [[0] * 13],
            [[True] * 14],
            [[float("nan")] * 14],
            [[float("inf")] * 14],
            [[0] * 14] * 6,
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                adapter.validate_output({"actions": rows, "execution_note": ""}, schema)
        adapter.validate_output(
            {"actions": [[0.01] * 14] * 5, "execution_note": "approach"}, schema
        )

    def test_remote_images_are_not_silently_fetched(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            adapter.prepare_prompt(
                {"input": [{"type": "input_image", "image_url": "https://example.com/image.png"}]},
                Path(tmp),
            )


DISCONNECTION = (
    "stream disconnected before completion: websocket closed by server before response.completed"
)
RECONNECT = {"type": "error", "message": f"Reconnecting... 2/5 ({DISCONNECTION})"}
FALLBACK = {
    "type": "item.completed",
    "item": {
        "id": "notice",
        "type": "error",
        "message": "Falling back from WebSockets to HTTPS transport. " + DISCONNECTION,
    },
}
COMPLETED = {"type": "turn.completed", "usage": {"input_tokens": 125, "output_tokens": 12}}


def structured_call(monkeypatch, tmp_path, records):
    monkeypatch.setattr(codex_structured.shutil, "which", lambda _: "/fake/codex")

    def run(command, **kwargs):
        directory = Path(command[command.index("-C") + 1])
        (directory / "output.json").write_text('{"text":"RISK: 3\\nWHY: uncertain"}')
        kwargs["stdout"].write("\n".join(json.dumps(record) for record in records) + "\n")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(codex_structured, "_run_process", run)
    client = codex_structured.CodexStructuredAdapter(
        ServiceSpec("codex_structured", {"model": "gpt-6-astra"})
    )
    client.start()
    return client.call(
        "generate",
        {
            "prompt": "Screen the supplied evidence",
            "images": [],
            "schema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        },
        {"directory": str(tmp_path / "call"), "effort": "medium"},
        CallContext("screen", "session", "request"),
    )


def test_structured_transport_recovery_requires_real_completed_response(monkeypatch, tmp_path):
    result = structured_call(monkeypatch, tmp_path, [RECONNECT, FALLBACK, COMPLETED])
    assert result == {"text": "RISK: 3\nWHY: uncertain"}
    call = json.loads((tmp_path / "call/call.json").read_text())
    assert call["transport_notices"] == [RECONNECT, FALLBACK]
    assert call["usage"] == COMPLETED["usage"]


@pytest.mark.parametrize(
    "records",
    [
        [RECONNECT, FALLBACK],
        [RECONNECT, {"type": "turn.failed", "error": {"message": "failed"}}, COMPLETED],
        [RECONNECT, COMPLETED, {"type": "turn.started"}],
        [RECONNECT, COMPLETED, FALLBACK],
        [{"type": "error", "message": "Authentication failed"}, COMPLETED],
        [{"type": "error", "message": "Reconnecting... 2/5 (unrecognized failure)"}, COMPLETED],
        [{"type": "error", "message": f"Reconnecting... 6/5 ({DISCONNECTION})"}, COMPLETED],
        [
            {"type": "item.completed", "item": {"type": "error", "message": "other error"}},
            COMPLETED,
        ],
        [{"type": "item.completed", "item": {"type": "command_execution"}}, COMPLETED],
    ],
)
def test_structured_recovery_never_accepts_failure_unknown_errors_or_tools(
    monkeypatch, tmp_path, records
):
    with pytest.raises(RuntimeError):
        structured_call(monkeypatch, tmp_path, records)
    assert not (tmp_path / "call/call.json").exists()


if __name__ == "__main__":
    unittest.main()
