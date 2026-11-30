"""Persistent, tool-free Codex judge transport for the supervision driver."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from robouse_rsi.integrations.providers.codex_events import is_recoverable_transport_notice

IMAGE_MARKER = re.compile(r"\[\[IMAGE:([^\]]+)\]\]|\(example picture, open it:\s*([^\n]+?)\)")
DISABLED_TOOLS = (
    "shell_tool",
    "unified_exec",
    "multi_agent",
    "multi_agent_v2",
    "skill_search",
)
USAGE_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
)


def _turn_usage(total, previous):
    """Codex exec reports session totals, including turns before exec resume."""
    if not isinstance(total, dict):
        raise RuntimeError("Codex cumulative usage is missing required counters")
    for counts in (total, previous):
        if counts is None:
            continue
        if not isinstance(counts, dict) or not {"input_tokens", "output_tokens"} <= counts.keys():
            raise RuntimeError("Codex cumulative usage is missing required counters")
        if any(
            type(counts.get(key, 0)) is not int or counts.get(key, 0) < 0 for key in USAGE_FIELDS
        ):
            raise RuntimeError("Codex cumulative usage counters must be nonnegative integers")
    previous = previous or {}
    usage = {key: total.get(key, 0) - previous.get(key, 0) for key in USAGE_FIELDS}
    if any(value < 0 for value in usage.values()):
        raise RuntimeError("Codex cumulative usage decreased within the resumed session")
    if usage["cached_input_tokens"] > usage["input_tokens"]:
        raise RuntimeError("Codex per-turn cached input exceeds per-turn input tokens")
    return usage


def _counter_path(directory, session_id):
    token = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
    return directory / f".codex-usage-{token}.json"


def _previous_usage(directory, session_id, model):
    path = _counter_path(directory, session_id)
    if not path.is_file():
        raise RuntimeError(
            "Cannot resume Codex judge without its previous cumulative usage counter"
        )
    counter = json.loads(path.read_text(encoding="utf-8"))
    if counter.get("session_id") != session_id or counter.get("model") != model:
        raise RuntimeError("Codex usage counter belongs to a different session or model")
    previous = counter.get("usage_cumulative")
    _turn_usage(previous, None)  # Validate the saved baseline before calling the model.
    return previous


def _save_usage(directory, session_id, model, total):
    path = _counter_path(directory, session_id)
    with tempfile.NamedTemporaryFile(
        mode="w", dir=directory, prefix=path.name, delete=False
    ) as stream:
        temporary = Path(stream.name)
        json.dump({"session_id": session_id, "model": model, "usage_cumulative": total}, stream)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_prompt(prompt: str, *, directory: Path, image: str | None = None):
    """Attach every explicit example image; never turn a missing image into text."""
    from PIL import Image

    images: list[str] = []

    def attach(source):
        path = Path(source.strip()).expanduser()
        path = (path if path.is_absolute() else directory / path).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Judge image is missing: {path}")
        with Image.open(path) as picture:
            picture.verify()
        value = str(path)
        if value not in images:
            images.append(value)
        return images.index(value) + 1

    def replace(match):
        source = match.group(1) or match.group(2)
        index = attach(source)
        return f"[Attached example image {index}: {images[index - 1]}]"

    prompt = IMAGE_MARKER.sub(replace, prompt)
    if image:
        index = attach(image)
        prompt += f"\nCurrent observation: attached image {index}.\n"
    prompt = (
        "Use only the supplied evidence and conversation. Do not use tools, shell, web, "
        "files, or delegation. Return the requested answer directly. "
        "Do not claim proposed actions executed.\n" + prompt
    )
    return prompt, images


def _completed_turn(records, *, session_id):
    completed_at = max(
        (i for i, r in enumerate(records) if r.get("type") == "turn.completed"), default=-1
    )
    failures = [
        r
        for i, r in enumerate(records)
        if r.get("type") == "turn.failed"
        or (
            r.get("type") == "error"
            and not (i < completed_at and is_recoverable_transport_notice(r))
        )
    ]
    if failures:
        raise RuntimeError(json.dumps(failures[-1], ensure_ascii=False)[:2000])
    turns = [r for r in records if r.get("type", "").startswith("turn.")]
    if not turns or turns[-1].get("type") != "turn.completed":
        raise RuntimeError("Codex judge did not complete its final turn")
    for index, record in enumerate(records):
        item = record.get("item", {})
        if index < completed_at and is_recoverable_transport_notice(record):
            continue
        if record.get("type", "").startswith("item.") and item.get("type") not in {
            "reasoning",
            "agent_message",
        }:
            raise RuntimeError("Tool activity is prohibited in the Codex judge")
    usage = turns[-1].get("usage", {})
    for key in ("input_tokens", "output_tokens"):
        if type(usage.get(key)) is not int or usage[key] < 0:
            raise RuntimeError("Codex judge did not report measured token usage")
    cached = usage.get("cached_input_tokens", 0)
    if type(cached) is not int or not 0 <= cached <= usage["input_tokens"]:
        raise RuntimeError("Codex judge reported invalid cached token usage")
    threads = [r["thread_id"] for r in records if r.get("thread_id")]
    thread = threads[-1] if threads else session_id
    if not thread or any(value != thread for value in threads):
        raise RuntimeError("Codex judge did not report one persistent session")
    if session_id and thread != session_id:
        raise RuntimeError("Codex judge resumed a different session")
    return thread, usage


def _recover_completed_attempt(options, out, started):
    metadata_path = out.with_suffix(".call.json")
    if not metadata_path.is_file():
        return False
    metadata = json.loads(metadata_path.read_text())
    if metadata.get("status") != "error" or not metadata.get("resume"):
        return False
    session = metadata["resume"]
    if options.resume not in (None, "", session):
        raise RuntimeError("Cannot replace the session of a failed judge attempt")
    # Only recover the old wrapper's rejection of a known transport notice.
    error = metadata.get("error", "")
    if not error.startswith("RuntimeError: "):
        raise RuntimeError("Failed judge attempt requires explicit recovery")
    notice = json.loads(error.removeprefix("RuntimeError: "))
    if not is_recoverable_transport_notice(notice):
        raise RuntimeError("Failed judge attempt is not a recoverable transport notice")
    source = Path(options.prompt).resolve()
    prompt, images = prepare_prompt(
        source.read_text(), directory=source.parent, image=options.image
    )
    if (
        metadata.get("model") != options.model
        or metadata.get("effort") != options.effort
        or metadata.get("images") != images
        or out.with_suffix(".prompt.txt").read_text() != prompt
    ):
        raise RuntimeError(
            "Cannot recover a judge attempt with different evidence or model settings"
        )
    previous = _previous_usage(out.parent, session, options.model)
    if previous != metadata.get("previous_usage_cumulative"):
        raise RuntimeError("Saved judge attempt has a different cumulative usage baseline")
    events = [
        json.loads(line) for line in out.with_suffix(".jsonl").read_text().splitlines() if line
    ]
    thread, total = _completed_turn(events, session_id=session)
    result = out.with_suffix(".out").read_text()
    answers = [
        r["item"].get("text")
        for r in events
        if r.get("type") == "item.completed" and r.get("item", {}).get("type") == "agent_message"
    ]
    if not result.strip() or not answers or result.strip() != answers[-1].strip():
        raise RuntimeError("Saved judge answer does not match the completed event")
    old = json.loads(out.read_text())
    duration = metadata.get("duration_ms")
    if type(duration) is not int or duration < 0 or old.get("duration_ms") != duration:
        raise RuntimeError("Saved judge attempt has inconsistent request timing")
    usage = _turn_usage(total, previous)
    archive_root = out.parent / f"{out.stem}.attempts"
    number = 1
    while (archive_root / f"attempt-{number:03d}").exists():
        number += 1
    archive = archive_root / f"attempt-{number:03d}"
    archive.mkdir(parents=True)
    for path in (
        out,
        metadata_path,
        out.with_suffix(".jsonl"),
        out.with_suffix(".out"),
        out.with_suffix(".prompt.txt"),
        out.with_suffix(".stderr.log"),
    ):
        if path.is_file():
            shutil.copy2(path, archive / path.name)
    _save_usage(out.parent, thread, options.model, total)
    record = {
        "result": result,
        "session_id": thread,
        "duration_ms": duration,
        "usage": {
            "input_tokens": usage["input_tokens"] - usage["cached_input_tokens"],
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": usage["cached_input_tokens"],
            "output_tokens": usage["output_tokens"],
        },
    }
    metadata.pop("error", None)
    metadata.update(
        session_id=thread,
        usage=usage,
        usage_cumulative=total,
        usage_scope="turn",
        usage_source="cumulative_difference",
        status="completed",
        transport_notices=[r for r in events if is_recoverable_transport_notice(r)],
        recovery={
            "kind": "recovered_completed_attempt",
            "new_model_call": False,
            "original_session_id": session,
            "prior_status": "error",
            "archive_directory": str(archive),
            "processing_duration_ms": round((time.monotonic() - started) * 1000),
        },
    )
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2))
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2))
    return True


def run_from_options(options):
    started = time.monotonic()
    out = Path(options.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    message = out.with_suffix(".out")
    events = out.with_suffix(".jsonl")
    stderr = out.with_suffix(".stderr.log")
    call = {
        "transport": "codex",
        "model": options.model,
        "effort": options.effort,
        "resume": options.resume,
        "images": [],
    }
    record = {"result": "", "session_id": options.resume or "", "duration_ms": 0}
    status = 1
    try:
        if _recover_completed_attempt(options, out, started):
            return 0
        if options.timeout <= 0:
            raise ValueError("Codex judge timeout must be positive")
        previous = (
            _previous_usage(out.parent, options.resume, options.model) if options.resume else None
        )
        call["previous_usage_cumulative"] = previous
        binary = shutil.which(getattr(options, "binary", "codex"))
        if not binary:
            raise FileNotFoundError("codex")
        source = Path(options.prompt).resolve()
        original = source.read_text(encoding="utf-8")
        if not original.strip():
            raise ValueError("Codex judge prompt is empty")
        prompt, images = prepare_prompt(original, directory=source.parent, image=options.image)
        call["images"] = images
        out.with_suffix(".prompt.txt").write_text(prompt, encoding="utf-8")
        command = [binary, "exec"]
        if options.resume:
            command += ["resume", "-c", 'sandbox_mode="read-only"']
        else:
            command += ["-s", "read-only", "-C", str(out.parent)]
        command += [
            "--ignore-user-config",
            "--skip-git-repo-check",
            "-m",
            options.model,
            "-c",
            f'model_reasoning_effort="{options.effort}"',
            "-c",
            'web_search="disabled"',
            "--enable",
            "skip_host_skill_discovery",
            "-c",
            "suppress_unstable_features_warning=true",
            "--json",
            "-o",
            str(message),
        ]
        for feature in DISABLED_TOOLS:
            command += ["--disable", feature]
        for path in images:
            command += ["-i", path]
        command += ["--"] + ([options.resume] if options.resume else []) + ["-"]
        env = os.environ.copy()
        for key in ("ASTRA_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY"):
            env.pop(key, None)
        message.unlink(missing_ok=True)
        with events.open("w") as stdout, stderr.open("w") as error_stream:
            completed = subprocess.run(
                command,
                input=prompt,
                text=True,
                cwd=out.parent,
                env=env,
                stdout=stdout,
                stderr=error_stream,
                timeout=options.timeout,
            )
        records = [json.loads(line) for line in events.read_text().splitlines() if line.strip()]
        thread, total = _completed_turn(records, session_id=options.resume)
        call["usage_cumulative"] = total
        call["transport_notices"] = [r for r in records if is_recoverable_transport_notice(r)]
        if completed.returncode:
            raise RuntimeError(f"Codex judge exited with status {completed.returncode}")
        result = message.read_text(encoding="utf-8")
        if not result.strip():
            raise RuntimeError("Codex judge returned an empty answer")
        usage = _turn_usage(total, previous)
        cached = usage.get("cached_input_tokens", 0)
        record.update(
            result=result,
            session_id=thread,
            usage={
                "input_tokens": usage["input_tokens"] - cached,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": cached,
                "output_tokens": usage["output_tokens"],
            },
        )
        _save_usage(out.parent, thread, options.model, total)
        call.update(
            session_id=thread,
            usage=usage,
            usage_scope="turn",
            usage_source="cumulative_difference",
            status="completed",
        )
        status = 0
    except Exception as error:
        detail = f"{type(error).__name__}: {error}"
        record.update(error=detail, result=json.dumps({"type": "error", "message": detail}))
        call.update(status="error", error=detail)
    record["duration_ms"] = round((time.monotonic() - started) * 1000)
    call["duration_ms"] = record["duration_ms"]
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    out.with_suffix(".call.json").write_text(
        json.dumps(call, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return status
