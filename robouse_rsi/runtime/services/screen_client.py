"""Transport bridge for the original Spotter screener through signed-in Codex.

Detection still builds its original messages and parses its original two-line
answer. This bridge only arranges evidence for the structured model service.
"""

import json
import time
import uuid
from pathlib import Path

from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry


class CodexScreenClient:
    def __init__(self, *, directory, model="gpt-6-astra", effort="medium", timeout=60):
        self.directory = Path(directory).resolve()
        self.model = model
        self.effort = effort
        self.timeout = timeout
        self.calls = []

    def call(self, messages, *, operation="generate", **options):
        if operation != "generate":
            raise ValueError("Screening requires generate")
        images, blocks = [], []
        for message in messages:
            parts = message["content"]
            if isinstance(parts, str):
                parts = [{"type": "text", "text": parts}]
            text = []
            for part in parts:
                if part["type"] == "text":
                    text.append(part["text"])
                elif part["type"] == "image_url":
                    images.append(part["image_url"]["url"])
                    text.append(f"[Image attachment {len(images)}]")
                else:
                    raise ValueError("Unsupported screening evidence")
            blocks.append(f"[{message['role']}]\n" + "\n".join(text))
        payload = {
            "prompt": (
                "Apply the screening instructions and evidence below. Put the requested "
                "two-line RISK/WHY answer verbatim in the JSON text field.\n\n"
                + "\n\n".join(blocks)
            ),
            "images": images,
            "schema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
                "additionalProperties": False,
            },
        }
        directory = self.directory / f"attempt-{len(self.calls) + 1:02d}-{uuid.uuid4().hex[:8]}"
        self.calls.append(str(directory))
        started = time.monotonic()
        with ServiceRuntime(
            {"model": ServiceSpec("codex_structured", {"model": self.model})},
            {"screen": RoleBinding("model", ("generate",))},
            builtin_registry(),
        ) as runtime:
            result = runtime.role("screen").call(
                payload,
                operation="generate",
                directory=str(directory),
                effort=self.effort,
                timeout=self.timeout,
            )
        # Codex has no chat max_tokens/temperature controls. Record that transport
        # difference instead of claiming the original local model knobs applied.
        (directory / "screen-transport.json").write_text(
            json.dumps(
                {
                    "engine": "codex",
                    "model": self.model,
                    "effort": self.effort,
                    "requested_chat_options": options,
                    "applied_chat_options": [],
                },
                indent=2,
            )
        )
        return {
            "choices": [{"message": {"content": result["text"]}}],
            "_transport": {"port": None, "elapsed_s": time.monotonic() - started},
        }
