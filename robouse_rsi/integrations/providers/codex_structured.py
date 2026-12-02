"""Tool-free multimodal JSON inference through the signed-in Codex CLI.

Roles provide prompts and schemas. This adapter knows nothing about benchmark
control, risk thresholds or repair decisions; one service can serve both roles.
"""

from __future__ import annotations

import base64
import json
import math
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from robouse_rsi.core.model_input import GenerationInput
from robouse_rsi.core.recording import record_evidence
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import settings
from robouse_rsi.integrations.providers.codex_events import is_recoverable_transport_notice
from robouse_rsi.integrations.providers.strict_schema import decode_strict, strict_schema


def _timeout_settings(options):
    timeout = float(options.get("timeout", 360))
    retries = options.get("timeout_retries", 0)
    if type(retries) is not int or not 0 <= retries <= 3:
        raise ValueError("timeout_retries must be an integer between zero and three")
    attempt_timeout = float(options.get("attempt_timeout", timeout / (retries + 1)))
    if any(not math.isfinite(value) or value <= 0 for value in (timeout, attempt_timeout)):
        raise ValueError("Structured inference timeouts must be finite and positive")
    return timeout, attempt_timeout, retries


def _live_process_group(group):
    """Only living members count: orphan zombies cannot execute another request."""
    members = []
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
            if int(fields[2]) == group and fields[0] != "Z":
                members.append(int(stat.parent.name))
        except (OSError, ValueError, IndexError):
            continue
    return members


def _run_process(command, *, input, text, env, stdout, stderr, timeout):
    """Stop the CLI and its process group before a timeout can be retried."""
    with subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        text=text,
        env=env,
        stdout=stdout,
        stderr=stderr,
        start_new_session=True,
    ) as process:
        try:
            process.communicate(input=input, timeout=timeout)
        except BaseException as exc:
            # Tools are disabled, but a configured CLI wrapper may still spawn
            # children. Killing only that wrapper leaves requests running during
            # the next attempt. Never signal the enclosing simulator's group.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("Codex process did not stop; refusing to retry") from exc
            cleanup_deadline = time.monotonic() + 5
            while _live_process_group(process.pid):
                if time.monotonic() >= cleanup_deadline:
                    raise RuntimeError(
                        "Codex process group did not stop; refusing to retry"
                    ) from exc
                time.sleep(0.01)
            raise
        return subprocess.CompletedProcess(command, process.returncode)


def _run_inference(command, *, prompt, env, directory, timeout, attempt_timeout, retries):
    """Retry transport timeouts within one deadline, retaining every failed attempt.

    This adapter cannot execute robot actions. Retrying its unchanged input cannot
    replay an action; callers still receive only one validated decision. A timeout
    has unknown model usage, which is recorded explicitly instead of counted as zero.
    """
    started = time.monotonic()
    deadline = started + timeout
    attempts = []
    for index in range(retries + 1):
        remaining = timeout if index == 0 else deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(command, timeout)
        limit = min(attempt_timeout, remaining)
        attempt_started = time.monotonic()
        failure = None
        with (
            (directory / "events.jsonl").open("w") as out,
            (directory / "stderr.log").open("w") as err,
        ):
            try:
                result = _run_process(
                    command,
                    input=prompt,
                    text=True,
                    env=env,
                    stdout=out,
                    stderr=err,
                    timeout=limit,
                )
            except subprocess.TimeoutExpired as exc:
                failure = exc
        attempt = {
            "attempt": index + 1,
            "status": "timeout" if failure else "exited",
            "timeout_seconds": limit,
            "duration_seconds": time.monotonic() - attempt_started,
            "elapsed_seconds": time.monotonic() - started,
        }
        if failure:
            archive = directory / "attempts" / f"attempt-{index + 1:03d}"
            archive.mkdir(parents=True)
            for name in ("events.jsonl", "stderr.log", "output.json"):
                source = directory / name
                if source.is_file():
                    shutil.copy2(source, archive / name)
            attempt.update(archive=str(archive), usage=None, usage_complete=False)
        else:
            attempt["exit_code"] = result.returncode
        attempts.append(attempt)
        (directory / "attempts.json").write_text(json.dumps(attempts, indent=2))
        record_evidence("llm", "request.attempt_finished", **attempt)
        if not failure:
            return result, attempts
        if index == retries or time.monotonic() >= deadline:
            raise failure
        # A partial output must never be mistaken for the next attempt's answer.
        (directory / "output.json").unlink(missing_ok=True)
    raise AssertionError("unreachable")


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

        if set(options) - {"directory", "effort", "timeout", "attempt_timeout", "timeout_retries"}:
            raise ValueError("Unknown structured inference options")
        timeout, attempt_timeout, retries = _timeout_settings(options)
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
            "--disable",
            "plugins",
            "--disable",
            "remote_plugin",
            "--disable",
            "apps",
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
        result, attempts = _run_inference(
            command + ["-"],
            prompt=prompt,
            env=env,
            directory=directory,
            timeout=timeout,
            attempt_timeout=attempt_timeout,
            retries=retries,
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
        record_evidence(
            "llm",
            "response.received",
            body={"raw_text": raw_text},
            usage=usage,
            usage_complete=len(attempts) == 1,
            attempts=attempts,
        )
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
                    "usage_complete": len(attempts) == 1,
                    "usage_scope": "completed_attempt",
                    "attempts": attempts,
                    "transport_notices": notices,
                },
                indent=2,
            )
        )
        return output
