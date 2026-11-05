"""Tool-free multimodal JSON inference through the signed-in Codex CLI.

Roles provide prompts and schemas. This adapter knows nothing about benchmark
control, risk thresholds or repair decisions; one service can serve both roles.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

from openrsi.core.model_input import GenerationInput
from openrsi.core.recording import record_evidence
from openrsi.core.services import BaseAdapter
from openrsi.integrations.configuration import settings
from openrsi.integrations.providers.codex_events import is_recoverable_transport_notice
from openrsi.integrations.providers.strict_schema import decode_strict, strict_schema


class CodexStructuredAdapter(BaseAdapter):
    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(spec, {"binary", "model"}, {"model"})

    def start(self):
        self.binary = shutil.which(self.config.get("binary", "codex"))
        if not self.binary:
            raise FileNotFoundError("codex")

    def call(self, operation, payload: GenerationInput, options, context):
        import jsonschema

        if set(options) - {"directory", "effort", "timeout"}:
            raise ValueError("Unknown structured inference options")
        directory = Path(options["directory"]).resolve()
        directory.mkdir(parents=True, exist_ok=False)
        effort = options.get("effort", "xhigh")
        if effort not in ("low", "medium", "high", "xhigh"):
            raise ValueError("Invalid reasoning effort")
        schema = payload["schema"]
        jsonschema.Draft202012Validator.check_schema(schema)
        (directory / "schema-original.json").write_text(json.dumps(schema, indent=2))
        (directory / "schema.json").write_text(json.dumps(strict_schema(schema), indent=2))
        prompt = (
            "Use only the attached evidence. Do not use tools, shell, web, files, or delegation. "
            "Return JSON matching the schema. Do not claim proposed actions executed.\n"
            + payload["prompt"]
        )
        (directory / "prompt.txt").write_text(prompt)
        command = [
            self.binary,
            "exec",
            "--ignore-user-config",
            "--ephemeral",
            "--skip-git-repo-check",
            "-C",
            str(directory),
            "-s",
            "read-only",
            "-m",
            self.config["model"],
            "-c",
            f'model_reasoning_effort="{effort}"',
            "-c",
            'web_search="disabled"',
            "--disable",
            "shell_tool",
            "--disable",
            "unified_exec",
            "--disable",
            "multi_agent",
            "--disable",
            "multi_agent_v2",
            "--disable",
            "skill_search",
            "--enable",
            "skip_host_skill_discovery",
            "-c",
            "suppress_unstable_features_warning=true",
            "--json",
            "--output-schema",
            str(directory / "schema.json"),
            "-o",
            str(directory / "output.json"),
        ]
        for index, source in enumerate(payload.get("images", [])):
            source = str(source)
            if source.startswith("data:image/"):
                header, encoded = source.split(",", 1)
                suffix = ".png" if "image/png" in header else ".jpg"
                image = directory / f"image-{index:03d}{suffix}"
                image.write_bytes(base64.b64decode(encoded, validate=True))
            else:
                image = directory / f"image-{index:03d}{Path(source).suffix}"
                shutil.copyfile(source, image)
            command.extend(["-i", str(image)])
        record_evidence(
            "llm",
            "request.submitted",
            prompt=prompt,
            images=payload.get("images", []),
            schema=strict_schema(schema),
            model=self.config["model"],
            effort=effort,
            visibility="cli_public_input",
        )
        env = os.environ.copy()
        for key in ("ASTRA_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY"):
            env.pop(key, None)
        with (
            (directory / "events.jsonl").open("w") as out,
            (directory / "stderr.log").open("w") as err,
        ):
            result = subprocess.run(
                command + ["-"],
                input=prompt,
                text=True,
                env=env,
                stdout=out,
                stderr=err,
                timeout=float(options.get("timeout", 360)),
            )
        if result.returncode:
            raise RuntimeError(f"Codex inference exit {result.returncode}: {directory}")
        records = [
            json.loads(x)
            for x in (directory / "events.jsonl").read_text().splitlines()
            if x.strip()
        ]
        turns = [r for r in records if r.get("type", "").startswith("turn.")]
        if (
            not turns
            or turns[-1].get("type") != "turn.completed"
            or any(r.get("type") == "turn.failed" for r in records)
        ):
            raise RuntimeError("Codex inference did not complete")
        completion_index = max(
            i for i, r in enumerate(records) if r.get("type") == "turn.completed"
        )
        notices = []
        for index, record in enumerate(records):
            if is_recoverable_transport_notice(record) and index < completion_index:
                notices.append(record)
                continue
            if record.get("type") == "error":
                raise RuntimeError("Codex reported an error")
            item = record.get("item", {})
            if item.get("type") == "error":
                raise RuntimeError("Codex reported an error item")
            if record.get("type", "").startswith("item.") and item.get("type") not in (
                None,
                "reasoning",
                "agent_message",
            ):
                raise RuntimeError("Tool activity is prohibited in structured inference")
        usage = turns[-1].get("usage", {})
        if any(type(usage.get(k)) is not int for k in ("input_tokens", "output_tokens")):
            raise RuntimeError("Missing measured model usage")
        raw_text = (directory / "output.json").read_text()
        record_evidence("llm", "response.received", body={"raw_text": raw_text}, usage=usage)
        output = json.loads(raw_text)
        output = decode_strict(output, schema)
        jsonschema.validate(output, schema)
        (directory / "call.json").write_text(
            json.dumps(
                {
                    "role": context.role,
                    "request_id": context.request_id,
                    "model": self.config["model"],
                    "images": [str(source) for source in payload.get("images", [])],
                    "effort": effort,
                    "usage": usage,
                    "transport_notices": notices,
                },
                indent=2,
            )
        )
        return output
