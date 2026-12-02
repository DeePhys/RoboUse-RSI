"""Codex CLI action service using signed-in ChatGPT credentials.

Responses-style context in, validated act function response out. No benchmark
object or budget state crosses this boundary; callers retain budget accounting.
"""

from __future__ import annotations

import base64
import json
import math
import os
import shutil
import subprocess
import uuid
from pathlib import Path

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import settings


def prepare_prompt(payload, directory):
    images = []

    def convert(value):
        if isinstance(value, dict):
            if value.get("type") == "input_image":
                url = value["image_url"]
                if not url.startswith("data:image/") or ";base64," not in url:
                    raise ValueError("Only inline observation images are supported")
                prefix, encoded = url.split(";base64,", 1)
                suffix = ".png" if prefix.endswith("png") else ".jpg"
                path = directory / f"image-{len(images) + 1:03d}{suffix}"
                path.write_bytes(base64.b64decode(encoded, validate=True))
                images.append(path)
                return {
                    "type": "image_attachment",
                    "attachment_index": len(images),
                    "original_detail": value.get("detail"),
                }
            return {k: convert(v) for k, v in value.items()}
        if isinstance(value, list):
            return [convert(v) for v in value]
        return value

    context = convert({"instructions": payload.get("instructions"), "input": payload["input"]})
    prompt = (
        "You are the decision policy for a simulated robot benchmark. Do not use shell, "
        "web, file tools, or delegate. All required observations are attached. "
        "Follow the robot task and action contract in the context below. "
        "Images are attached in attachment_index order; match each to its position "
        "in the chronological context. Earlier images are history, not current state. "
        "Return only JSON arguments for the act function: actions and execution_note. "
        "Do not return a function-call envelope. Never claim an action has executed "
        "before receiving execution feedback.\n" + json.dumps(context, ensure_ascii=False)
    )
    return prompt, images


def validate_output(result, schema):
    if not isinstance(result, dict) or set(result) != {"actions", "execution_note"}:
        raise ValueError("Codex returned invalid action fields")
    note = result["execution_note"]
    if not isinstance(note, str) or len(note) > 400:
        raise ValueError("Invalid execution note")
    rows = result["actions"]
    bounds = schema["properties"]["actions"]
    if (
        not isinstance(rows, list)
        or not bounds.get("minItems", 1) <= len(rows) <= bounds["maxItems"]
    ):
        raise ValueError("Invalid action horizon")
    for row in rows:
        if not isinstance(row, list) or len(row) != 14:
            raise ValueError("Invalid action dimensions")
        if any(type(x) not in (int, float) or not math.isfinite(x) for x in row):
            raise ValueError("Nonfinite or nonnumeric action")


def generate(payload, *, directory, binary, model, effort, timeout):
    from robouse_rsi.core.recording import record_evidence

    schema = payload["tools"][0]["parameters"]
    (directory / "schema.json").write_text(json.dumps(schema))
    prompt, images = prepare_prompt(payload, directory)
    (directory / "prompt.txt").write_text(prompt)
    record_evidence(
        "llm",
        "request.submitted",
        prompt=prompt,
        images=[str(p) for p in images],
        schema=schema,
        model=model,
        effort=effort,
        visibility="cli_public_input",
    )
    if effort not in ("low", "medium", "high", "xhigh"):
        raise ValueError(f"Unsupported Codex reasoning effort: {effort}")
    command = [
        binary,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "-C",
        str(directory),
        "-s",
        "read-only",
        "-m",
        model,
        "-c",
        f"model_reasoning_effort={json.dumps(effort)}",
        "--json",
        "--output-schema",
        str(directory / "schema.json"),
        "-o",
        str(directory / "action.json"),
    ]
    for path in images:
        command.extend(["-i", str(path)])
    command.append("-")
    env = os.environ.copy()
    # Codex uses its own signed-in ChatGPT credentials, never the API-key path.
    for key in ("ASTRA_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY"):
        env.pop(key, None)
    with (
        (directory / "events.jsonl").open("w") as events,
        (directory / "stderr.log").open("w") as errors,
    ):
        proc = subprocess.run(
            command, input=prompt, text=True, stdout=events, stderr=errors, env=env, timeout=timeout
        )
    if proc.returncode:
        raise RuntimeError(f"Codex request failed with exit {proc.returncode}; see {directory}")
    records = [
        json.loads(line)
        for line in (directory / "events.jsonl").read_text().splitlines()
        if line.strip()
    ]
    completed = [r for r in records if r.get("type") == "turn.completed"]
    if not completed or any(r.get("type") in ("turn.failed", "error") for r in records):
        raise RuntimeError("Codex did not complete the inference turn")
    usage = completed[-1].get("usage", {})
    if any(type(usage.get(k)) is not int for k in ("input_tokens", "output_tokens")):
        raise RuntimeError("Missing actual Codex usage; refusing fabricated accounting")
    record_evidence("llm", "usage.reported", usage=usage)
    raw_text = (directory / "action.json").read_text()
    record_evidence("llm", "response.received", body={"raw_text": raw_text}, usage=usage)
    result = json.loads(raw_text)
    validate_output(result, schema)
    response = {
        "id": "codex-" + uuid.uuid4().hex,
        "status": "completed",
        "output": [
            {
                "type": "function_call",
                "name": "act",
                "call_id": "act-" + uuid.uuid4().hex,
                "arguments": json.dumps(result),
            }
        ],
        "usage": {
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "input_tokens_details": {"cached_tokens": usage.get("cached_input_tokens", 0)},
        },
    }
    return response


class CodexActionAdapter(BaseAdapter):
    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(spec, {"binary", "model"}, {"model"})

    def start(self):
        self.binary = shutil.which(self.config.get("binary", "codex"))
        if self.binary is None:
            raise FileNotFoundError("Codex executable was not found")

    def call(self, operation, payload, options, context):
        if set(options) - {"directory", "effort", "timeout"}:
            raise ValueError("unknown Codex action options")
        directory = Path(options["directory"])
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "service-call.json").write_text(
            json.dumps(
                {
                    "adapter": "codex_actions",
                    "role": context.role,
                    "session": context.session,
                    "request_id": context.request_id,
                    "model": self.config["model"],
                    "effort": options.get("effort", "xhigh"),
                },
                indent=2,
            )
        )
        return generate(
            payload,
            directory=directory,
            binary=self.binary,
            model=self.config["model"],
            effort=options.get("effort", "xhigh"),
            timeout=options.get("timeout", 600),
        )
