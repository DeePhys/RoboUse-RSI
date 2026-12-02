"""Failure-cause diagnosis, distinct from deciding whether failure occurred."""

import json
import re
from collections.abc import Mapping
from typing import Any

from robouse_rsi.context.assembly.diagnosis import build_messages
from robouse_rsi.evaluation.detection.types import DetectionInput, DetectionOutput

VALID_FAILURE_TYPES = ("missed", "slipped", "dropped", "misaligned", "other")

_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def _extract_json(text: str) -> dict[str, Any] | None:
    # Qwen3.5-hybrid emits a <think>...</think> reasoning block before the
    # real answer even at temperature=0 (confirmed 2026-09-08 smoke test).
    # Strip it before the greedy `{.*}` regex fallback below, or a stray
    # brace inside the reasoning text could make that regex span from the
    # wrong opening brace all the way to the real JSON's closing one.
    text = _THINK_BLOCK_RE.sub("", text)
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:]
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    match = _JSON_OBJECT_RE.search(text)
    if match is None:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _validate_parsed(parsed: Mapping[str, Any]) -> dict[str, Any] | None:
    failure_type = parsed.get("failure_type")
    object_in_gripper = parsed.get("object_in_gripper")
    correction = parsed.get("correction")
    if failure_type not in VALID_FAILURE_TYPES:
        return None
    if not isinstance(object_in_gripper, bool):
        return None
    if not isinstance(correction, str) or not correction.strip():
        return None
    return {
        "failure_type": failure_type,
        "object_in_gripper": object_in_gripper,
        "correction": correction.strip(),
    }


def call_vlm(vlm_input, *, service, temperature=0.0, max_tokens=800):
    """Diagnose a known failure; retry one malformed answer without claiming confidence."""
    messages = build_messages(vlm_input)
    last_raw = ""
    for attempt in range(2):
        payload_messages = messages
        if attempt == 1:
            # stricter reminder appended as a fresh user turn, per spec:
            # "retry once on parse failure"
            payload_messages = messages + [
                {
                    "role": "user",
                    "content": (
                        "Your previous reply was not valid JSON matching the "
                        "required schema. Reply with ONLY the JSON object, "
                        "nothing else -- no markdown fences, no explanation."
                    ),
                }
            ]
        body = service.call(
            payload_messages,
            temperature=temperature,
            max_tokens=max_tokens,
            chat_template_kwargs={"enable_thinking": False},
        )
        raw_text = body["choices"][0]["message"]["content"]
        last_raw = raw_text
        parsed = _extract_json(raw_text)
        validated = _validate_parsed(parsed) if isinstance(parsed, Mapping) else None
        if validated is not None:
            validated["raw_response"] = raw_text
            validated["parse_error"] = False
            validated["attempts"] = attempt + 1
            return validated
    return {"parse_error": True, "raw_response": last_raw, "attempts": 2}


def detect(request: DetectionInput, *, service) -> DetectionOutput:
    """Diagnosis requires an explicit upstream failure finding; parsing is not detection."""
    from robouse_rsi.context.assembly.diagnosis import VlmDiagnosisInput

    if request.metadata.get("failure_confirmed") is not True:
        return DetectionOutput(
            None,
            None,
            "Failure diagnosis requires an upstream failure finding",
            category="diagnosis",
            source="vlm_diagnosis",
            status="unknown",
        )
    observation = request.observation
    try:
        result = call_vlm(
            VlmDiagnosisInput(
                request.task,
                bool(observation.get("gripper_open", False)),
                observation.get("prefailure_primary_frames", ()),
                observation.get("prefailure_wrist_frames", ()),
                observation.get("current_frames", {}),
                bool(observation.get("prefailure_frames_synthetic", False)),
            ),
            service=service,
        )
    except Exception as exc:
        return DetectionOutput(
            None, None, str(exc), category="diagnosis", source="vlm_diagnosis", status="error"
        )
    if result.get("parse_error"):
        return DetectionOutput(
            None,
            None,
            "Failure diagnosis could not be parsed",
            category="diagnosis",
            source="vlm_diagnosis",
            status="unknown",
            details=result,
        )
    return DetectionOutput(
        None,
        None,
        result["failure_type"],
        category="diagnosis",
        label=result["failure_type"],
        correction=result["correction"],
        source="vlm_diagnosis",
        details=result,
    )
