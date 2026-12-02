# Adapted for RoboUse-RSI: package imports and shared execution/recording boundaries.
# Copyright 2026 PyRUA-Lean Contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0

"""Own model calls, deadlines, code execution and feedback for a tool dialogue.

Flow control is injected from methods; actual requests use the shared recorder.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from robouse_rsi.context.memory.conversation import ConversationMemory
from robouse_rsi.core.recording import current_sink, recording_scope
from robouse_rsi.execution.code.dialogue.model import DialogueModel
from robouse_rsi.execution.code.dialogue.toolkit import ArmToolkit
from robouse_rsi.execution.code.primitives.cells import ArmResult
from robouse_rsi.integrations.providers.code_protocol import _resize_png, image_part, openai_tools
from robouse_rsi.orchestration.workflows.code_dialogue import CodeDialogueWorkflow

#: Retries of one chat request on transport / 5xx / 429 errors.
DEFAULT_RETRIES = 10
#: Seconds one chat request may take (a 40-call episode on a slow model needs it).
DEFAULT_TIMEOUT_S = 900.0
#: Reminders sent when the model replies without a tool call before the episode is over.
DEFAULT_NUDGES = 2
NUDGE_TEXT = (
    "The episode is not over: the simulator has not reported success and you have not "
    "called `finish`. Continue by calling the `python` tool, or call `finish`."
)
#: One message carries every image the turn produced; ``sources`` names the calls they came from.
IMAGE_NOTE = "Images returned by tool call {sources}; they are not part of the text result."

#: ``post(url, json_body, timeout_s) -> (status_code, parsed_json_or_text)``.
Transport = Callable[[str, dict[str, Any], float], tuple[int, Any]]


class OpenAIRuntimeError(RuntimeError):
    """The provider failed for good (after the retries)."""


class _Transcript:
    """The actual ordered input history; storage is provided by runtime."""

    def __init__(self, out_dir):
        self.memory = ConversationMemory(source="python_cells")
        self._image_index = 0

    @property
    def messages(self):
        return self.memory.messages()

    @property
    def recorded(self):
        return self.messages

    def add(self, message, images=None):
        sent = dict(message)
        if images:
            parts = (
                [{"type": "text", "text": sent["content"]}]
                if isinstance(sent.get("content"), str) and sent["content"]
                else []
            )
            parts.extend(image_part(data) for _, data in images)
            self._image_index += len(images)
            sent["content"] = parts
        self.memory.append(sent)


def _usage_fields(usage: dict[str, Any] | None) -> dict[str, int]:
    usage = usage or {}
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    cached = int(((usage.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)
    reasoning = int(((usage.get("completion_tokens_details") or {}).get("reasoning_tokens")) or 0)
    return {"prompt": prompt, "completion": completion, "cached": cached, "reasoning": reasoning}


def _tool_result_text(result: ArmResult) -> str:
    """The text block of a tool result, exactly what the MCP server would send."""

    return result.content_blocks[0]["text"]


def _execute_with_deadline(
    arm_toolkit: ArmToolkit,
    name: str,
    arguments: dict[str, Any],
    remaining_s: float,
    on_timeout: Callable[[], None] | None,
) -> ArmResult:
    """Run one tool call, stopping the episode if it is still running at the deadline.

    A cell can loop over primitives for minutes; this loop *is* the host thread, so without a
    timer the wall-clock budget would only be noticed after the cell returned (the Codex and
    Claude runtimes stop the robot from the host while the agent process keeps running).  The
    timer fires ``on_timeout``, which makes the next primitive raise ``EpisodeFinished``.
    """

    if on_timeout is None:
        return arm_toolkit.execute_tool(name, arguments)
    if remaining_s <= 0:
        # Already out of budget: stop first, so the cell's very first primitive raises instead of
        # running unbounded (a timer with a non-positive delay is the same as none at all).
        on_timeout()
        return arm_toolkit.execute_tool(name, arguments)
    timer = threading.Timer(remaining_s, on_timeout)
    timer.daemon = True
    timer.start()
    try:
        return arm_toolkit.execute_tool(name, arguments)
    finally:
        timer.cancel()


def _parse_arguments(raw: Any) -> tuple[dict[str, Any] | None, str | None]:
    if isinstance(raw, dict):
        return raw, None
    if raw is None or raw == "":
        return {}, None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        return None, f"tool arguments are not valid JSON: {exc}"
    if not isinstance(parsed, dict):
        return None, "tool arguments must be a JSON object"
    return parsed, None


def run_openai_agent(
    prompt_text: str,
    image_paths: list[str | Path],
    arm_toolkit: ArmToolkit,
    *,
    model: str,
    base_url: str,
    api_key: str | None,
    max_turns: int | None,
    budget_s: float,
    out_dir: str | Path,
    arm: str = "cells",
    temperature: float | None = None,
    max_tokens: int | None = 4096,
    extra_body: dict[str, Any] | None = None,
    tool_choice: str = "auto",
    image_max_side: int = 0,
    nudges: int = DEFAULT_NUDGES,
    retries: int = DEFAULT_RETRIES,
    request_timeout_s: float = DEFAULT_TIMEOUT_S,
    transport: Transport | None = None,
    on_timeout: Callable[[], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    should_stop: Callable[[], bool] | None = None,
    workflow=None,
) -> dict[str, Any]:
    """Run one episode's agent loop; returns the ``generation`` record.

    ``status`` is ``completed`` (the agent finished, stopped calling tools, or
    spent its decision budget), ``timeout`` (``budget_s`` expired:
    ``on_timeout`` is called first) or ``error`` (the provider failed after
    ``retries``); ``returncode`` mirrors the Claude runtime: 0 clean, 2 after
    a provider error, ``None`` on timeout.  ``extra_body`` is merged into
    every request (``reasoning_effort``, ``chat_template_kwargs`` ...).
    ``tool_choice`` is OpenAI's: ``auto`` lets the model answer in text,
    ``required`` makes every reply a tool call (``python`` or ``finish``),
    which small thinking models need (they otherwise think and emit nothing).
    ``image_max_side`` downscales every image the model receives (0 keeps the
    native 1024 px that the prompt's pixel coordinates refer to).
    ``should_stop`` is asked between requests, between retries and during a rate
    limit's wait: once it answers true the loop ends there (``completed``) without
    another request.  It is how a host says that whoever owns the environment has
    ended the episode, so that nothing the model could still write would count.
    """

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    decision_model = DialogueModel(
        transport, base_url, timeout_s=request_timeout_s, retries=retries
    )
    # The deadline can be noticed by the tool timer and again by the loop; the robot is stopped
    # once either way, so make the hook itself fire once (the Claude runtime's contract).
    timeout_fired = False

    def stop_once() -> None:
        nonlocal timeout_fired
        if timeout_fired or on_timeout is None:
            return
        timeout_fired = True
        on_timeout()

    tools = openai_tools(arm_toolkit.get_tools_spec())
    transcript = _Transcript(out_dir)
    started = time.perf_counter()

    def event(kind, **fields):
        from robouse_rsi.core.recording import record_evidence

        if kind == "tool":
            record_evidence("runtime", "tool_results", record=fields)
        else:
            record_evidence("runtime", "code_dialogue." + kind, **fields)

    # 1. The prompt + the card images, as one user message.
    card_images: list[tuple[str, bytes]] = []
    scales: list[float] = []
    for path in image_paths:
        data, scale = _resize_png(Path(path).read_bytes(), image_max_side)
        card_images.append((Path(path).name, data))
        scales.append(scale)
    text = prompt_text
    if any(s != 1.0 for s in scales):
        factor = min(scales)
        text += (
            f"\n\nNote: every image you receive is downscaled by {factor:.3f} "
            "(multiply pixel coordinates you read off an image by "
            f"{1 / factor:.3f} before using them as 1024x1024 coordinates)."
        )
    transcript.add({"role": "user", "content": text}, card_images)

    totals = {"prompt": 0, "completion": 0, "cached": 0, "reasoning": 0}
    request_profile: list[int] = []
    tool_calls: dict[str, int] = {}
    tool_requests: list[dict[str, Any]] = []
    status = "completed"
    returncode: int | None = 0
    finish_reasons: list[str | None] = []
    #: Replies allowed after the decision budget ended the episode on the robot
    #: (the refused call told the model to call ``finish``; give it one reply to do so).

    def remaining() -> float:
        return budget_s - (time.perf_counter() - started)

    def over() -> bool:
        return bool(should_stop is not None and should_stop())

    def wait(seconds: float) -> None:
        """Sleep, in slices short enough to notice that the episode has been ended."""

        if should_stop is None:
            sleep(seconds)
            return
        until = time.perf_counter() + seconds
        while not over():
            left = until - time.perf_counter()
            if left <= 0:
                break
            sleep(min(1.0, left))

    decision_id = None

    def ask():
        nonlocal decision_id
        decision_id = uuid4().hex
        body: dict[str, Any] = {
            "model": model,
            "messages": transcript.messages,
            "tools": tools,
            "tool_choice": tool_choice,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens:  # 0 / None: do not send the field at all (o-series reject max_tokens)
            body["max_tokens"] = max_tokens
        if extra_body:
            body.update(extra_body)
        with recording_scope(current_sink(), decision_id, "planner"):
            return decision_model.generate(
                body,
                message_count=len(transcript.messages),
                remaining=remaining,
                over=over,
                wait=wait,
                event=event,
            )

    def remember(response):
        usage = _usage_fields(response.get("usage"))
        for key in totals:
            totals[key] += usage[key]
        request_profile.append(totals["prompt"])  # cumulative, as the Claude runtime reports it
        choice = response["choices"][0]
        finish_reasons.append(choice.get("finish_reason"))
        message = choice.get("message") or {}
        calls = message.get("tool_calls") or []
        content = message.get("content")
        # A reply with no tool calls must replay with a string content: providers reject
        # {"role": "assistant", "content": null} without tool_calls (a thinking model that
        # spent its whole budget reasoning produces exactly that).
        assistant: dict[str, Any] = {
            "role": "assistant",
            "content": content if (calls or isinstance(content, str)) else "",
        }
        if calls:
            assistant["tool_calls"] = calls
        reasoning = message.get("reasoning_content") or message.get("reasoning")
        transcript.add(assistant)

        event(
            "assistant",
            tool_calls=[c.get("function", {}).get("name") for c in calls],
            text_chars=len(assistant["content"] or "")
            if isinstance(assistant["content"], str)
            else 0,
            reasoning_chars=len(reasoning or ""),
            finish_reason=choice.get("finish_reason"),
            usage=usage,
        )

        if not calls and tool_choice == "required":
            decision_model.warnings.append(
                f"request {decision_model.requests}: no tool call despite tool_choice=required "
                f"(finish_reason={choice.get('finish_reason')!r})"
            )
        return calls

    def execute(calls):
        pending_images: list[tuple[str, bytes]] = []
        image_sources: list[str] = []
        malformed = 0
        for index, call in enumerate(calls):
            function = call.get("function") or {}
            name = function.get("name") or ""
            call_id = call.get("id") or f"call_{decision_model.requests}_{index}"
            call["id"] = call_id  # the replayed assistant message must carry the id we answer
            tool_calls[name] = tool_calls.get(name, 0) + 1
            arguments, problem = _parse_arguments(function.get("arguments"))
            t0 = time.perf_counter()
            if problem:
                malformed += 1
                result = ArmResult({"error": problem})
            else:

                def invoke(name=name, arguments=arguments):
                    return _execute_with_deadline(
                        arm_toolkit, name, arguments or {}, remaining(), stop_once
                    )

                sink = current_sink()
                with recording_scope(sink, decision_id, "operator"):
                    result = (
                        sink.call(
                            "runtime",
                            name,
                            invoke,
                            arguments or {},
                            metadata={"tool_call_id": call_id},
                        )
                        if sink
                        else invoke()
                    )
            elapsed = time.perf_counter() - t0
            tool_requests.append(
                {"request": decision_model.requests, "tool": name, "elapsed_s": round(elapsed, 3)}
            )
            transcript.add(
                {"role": "tool", "tool_call_id": call_id, "content": _tool_result_text(result)}
            )
            names = result.result.get("images") or []
            call_images: list[tuple[str, bytes]] = []
            for position, data in enumerate(result.images):
                label = names[position] if position < len(names) else f"image_{position}"
                png, _ = _resize_png(data, image_max_side)
                call_images.append((f"{label}.png" if not label.endswith(".png") else label, png))
            if call_images:
                image_sources.append(f"{call_id} ({', '.join(name for name, _ in call_images)})")
                pending_images.extend(call_images)
            event(
                "tool",
                tool=name,
                input=arguments if problem is None else function.get("arguments"),
                output=result.result,
                returned_images=[image_part(data) for _, data in call_images],
                call_id=call_id,
                elapsed_s=round(elapsed, 3),
                ok="error" not in result.result,
                images=len(call_images),
                terminated=arm_toolkit.robo._reported_success(),
            )
        if pending_images:
            transcript.add(
                {
                    "role": "user",
                    "content": IMAGE_NOTE.format(sources="; ".join(image_sources)),
                },
                pending_images,
            )

        return malformed

    def nudge(left):
        transcript.add({"role": "user", "content": NUDGE_TEXT})
        event("nudge", left=left)

    context = SimpleNamespace(
        remaining=remaining,
        over=over,
        ask=ask,
        remember=remember,
        execute=execute,
        nudge=nudge,
        warn=decision_model.warnings.append,
        budget_exhausted=lambda: arm_toolkit.turn_budget_exhausted,
        finished=lambda: arm_toolkit.finish is not None,
        terminal=lambda: (
            arm_toolkit.finish is not None
            or arm_toolkit.robo._reported_success()
            or arm_toolkit.turn_budget_exhausted
        ),
    )
    status = (workflow or CodeDialogueWorkflow(nudges=max(0, nudges))).run(context)
    returncode = None if status == "timeout" else 0 if status == "completed" else 2
    if status == "timeout":
        stop_once()

    return {
        "runtime": "openai",
        "model": model,
        "models": [model],
        "base_url": base_url,
        "input_tokens": totals["prompt"],
        "cached_input_tokens": totals["cached"],
        "output_tokens": totals["completion"],
        "reasoning_output_tokens": totals["reasoning"],
        "total_tokens": totals["prompt"] + totals["completion"],
        "requests": decision_model.requests,
        "request_profile": request_profile,
        "request_latency_s": decision_model.latencies,
        "finish_reasons": finish_reasons,
        "turns": len(arm_toolkit.turns),
        "tool_calls": tool_calls,
        "tool_requests": tool_requests,
        "errors": decision_model.errors,
        "warnings": decision_model.warnings,
        "compactions": 0,
        "max_turns_hit": False,
        "status": status,
        "returncode": returncode,
        "elapsed_s": round(time.perf_counter() - started, 3),
        "messages": len(transcript.recorded),
        "images_sent": transcript._image_index,
        "options": {
            "model": model,
            "max_turns": max_turns,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "extra_body": extra_body or {},
            "tool_choice": tool_choice,
            "image_max_side": image_max_side,
            "nudges": nudges,
            "retries": retries,
            "request_timeout_s": request_timeout_s,
            "images": len(image_paths),
        },
    }


__all__ = [
    "DEFAULT_NUDGES",
    "DEFAULT_RETRIES",
    "DEFAULT_TIMEOUT_S",
    "IMAGE_NOTE",
    "NUDGE_TEXT",
    "OpenAIRuntimeError",
    "image_part",
    "openai_tools",
    "run_openai_agent",
]
