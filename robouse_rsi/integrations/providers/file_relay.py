"""Structured model requests over a shared directory; credentials stay at the worker.

Adapted from user/fyhong/emerge-embodiedevo-v02 (7ddc2e3).
Transport files are temporary exchange records, not a second experiment format.
"""

import base64
import json
import math
import mimetypes
import time
from pathlib import Path
from uuid import uuid4

from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import settings
from robouse_rsi.integrations.transport.file_exchange import write_message


class FileRelayAdapter(BaseAdapter):
    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(spec, {"directory", "timeout", "max_requests"}, {"directory"})
        self.root = Path(self.config["directory"]) / ("session-" + uuid4().hex)
        self.count = 0
        limit = self.config.get("max_requests", 16)
        if type(limit) is not int or limit < 1:
            raise ValueError("max_requests must be positive")

    def start(self):
        self.root.mkdir(parents=True, exist_ok=True)

    def call(self, operation, payload, options, context):
        import jsonschema

        if set(options) - {"directory", "timeout", "effort"}:
            raise ValueError("Unknown file relay options")
        if self.count >= self.config.get("max_requests", 16):
            raise RuntimeError("Model request budget exhausted")
        timeout = float(options.get("timeout", self.config.get("timeout", 360)))
        if not math.isfinite(timeout) or not 0 < timeout <= 3600:
            raise ValueError("Model timeout must be in (0,3600]")
        jsonschema.Draft202012Validator.check_schema(payload["schema"])
        request_payload = dict(payload)
        images = []
        for source in payload.get("images", []):
            if str(source).startswith(("data:", "https://", "http://")):
                images.append(str(source))
            else:
                path = Path(source)
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                if not mime.startswith("image/"):
                    raise ValueError("Expected an image file")
                images.append(f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode())
        request_payload["images"] = images
        self.count += 1
        request_id = f"call-{self.count:06d}"
        request = {
            "id": request_id,
            "role": context.role,
            "payload": request_payload,
            "options": {k: v for k, v in options.items() if k != "directory"},
            "deadline": time.time() + timeout,
        }
        pending = self.root / (request_id + ".request.json")
        write_message(pending, request)
        response = self.root / (request_id + ".response.json")
        deadline = time.monotonic() + timeout
        while not response.exists():
            if time.monotonic() >= deadline:
                (self.root / (request_id + ".cancel")).touch()
                raise TimeoutError(f"Model request expired: {request_id}")
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        value = json.loads(response.read_text())
        if value.get("id") != request_id:
            raise ValueError("Mismatched model response id")
        # Preserve the exact provider-side public request/reply, including token usage.
        for event in value.get("evidence", []):
            if event.get("event") in {"request.submitted", "response.received"}:
                record_evidence("llm", event["event"], **event["data"])
        if value.get("error"):
            raise RuntimeError(value["error"])
        result = value["result"]
        jsonschema.validate(result, payload["schema"])
        return result
