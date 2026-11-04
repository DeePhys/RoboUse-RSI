# Adapted from RoboProbe (Apache-2.0); see licenses/RoboProbe-Apache-2.0.txt.
"""Write RoboProbe transcripts and diagnostic evidence with credential redaction."""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from openrsi.components.agent.roboprobe.images import vision_model_view_array
from openrsi.components.agent.roboprobe.joint import JointAgentPolicy
from openrsi.config.roboprobe import client_config_from_env
from openrsi.core.roboprobe import SCHEMA_VERSION, InfrastructureFailure
from openrsi.runtime.roboprobe.live_frames import LiveFrameRecorder

_MIN_SECRET_LEN = 4

def _transcript_secrets(env: Mapping[str, str]) -> set[str]:
    secrets: set[str] = set()
    # A comma-separated list, because the run rotates over several keys when one
    # is throttled. Each named variable is redacted by value, and by name too:
    # the name is not a secret, but a transcript has no reason to carry it.
    key_envs = str(client_config_from_env(env)["api_key_env"])
    for key_env in (part.strip() for part in str(key_envs).split(",")):
        if not key_env:
            continue
        secrets.add(key_env)
        api_key_value = env.get(key_env, "")
        if api_key_value:
            secrets.add(str(api_key_value))
    for name, value in env.items():
        if not value or len(str(value)) < _MIN_SECRET_LEN:
            continue
        lowered = name.lower()
        if "api_key" in lowered or lowered.endswith("_key") or "secret" in lowered:
            secrets.add(str(value))
    return secrets


def _sanitize_for_transcript(value: Any, secrets: set[str]) -> Any:
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(token in lowered for token in ("api-key", "api_key", "authorization")):
                sanitized[key] = "[redacted]"
                continue
            sanitized[key] = _sanitize_for_transcript(item, secrets)
        return sanitized
    if isinstance(value, list):
        return [_sanitize_for_transcript(item, secrets) for item in value]
    if isinstance(value, str):
        if value.startswith("data:image/"):
            return "[image omitted]"
        lowered = value.lower()
        if any(token in lowered for token in ("api-key", "api_key", "authorization", "bearer ")):
            return "[redacted]"
        for secret in secrets:
            if len(secret) >= _MIN_SECRET_LEN and secret in value:
                return "[redacted]"
        return value
    return value


def _transcript_path(trace_dir: str, run_id: str, layout_id: int | None) -> Path:
    layout_segment = f"layout-{layout_id}" if layout_id is not None else "layout-unknown"
    return Path(trace_dir) / run_id / layout_segment / "l3_inspect_transcript.json"


def _write_json_atomically(path: Path, payload: Mapping[str, Any]) -> None:
    """Replace the transcript in one step so a reader never sees half of it.

    The transcript is rewritten whole after every turn, and the console reads it
    while the episode runs, so a plain write would expose truncated JSON.
    """
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _live_frame_recorder(
    trace_dir: str | None, env: Mapping[str, str], policy: JointAgentPolicy
) -> LiveFrameRecorder | None:
    """Record frames beside the transcript, for the console's live panel."""
    if not trace_dir:
        return None
    try:
        run_id = env.get("ROBODOJO_RUN_ID", "l3-inspect")
        layout_id = policy.audit_config().get("scene", {}).get("init_seed")
        return LiveFrameRecorder(_transcript_path(trace_dir, run_id, layout_id).parent)
    except Exception as error:
        print(f"[L3 inspect] live frames unavailable: {error}", flush=True)
        return None


def _model_view_images(
    images: Mapping[str, Any], env: Mapping[str, str]
) -> dict[str, Any]:
    """Match the planner's camera flips/masks when dumping live frames."""
    return {
        name: vision_model_view_array(image, name, env)
        for name, image in images.items()
    }


def _write_transcript(
    policy: JointAgentPolicy | None,
    task_env: Any,
    env: Mapping[str, str],
    *,
    termination_reason: str | None,
    failure_kind: str | None,
    error_message: str | None = None,
    instruction: str | None = None,
    turns: list[dict[str, Any]] | None = None,
    in_progress: bool = False,
) -> None:
    directory = env.get("L3_INSPECT_TRACE_DIR")
    if not directory:
        return
    run_id = env.get("ROBODOJO_RUN_ID", "l3-inspect")
    layout_id: int | None = None
    if policy is not None and hasattr(policy, "audit_config"):
        layout_id = policy.audit_config().get("scene", {}).get("init_seed")
    path = _transcript_path(directory, run_id, layout_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    secrets = _transcript_secrets(env)
    # RoboDojo initializes success=True while an environment is still active.
    # It becomes an outcome only after normal episode finalization; transport
    # failures and live snapshots must not claim that the task was completed.
    official_success = list(getattr(task_env, "success", []))
    if in_progress or failure_kind == "infrastructure":
        official_success = [None] * len(official_success)
    if policy is None or not hasattr(policy, "audit_config"):
        result = _sanitize_for_transcript(
            {
                "schema_version": SCHEMA_VERSION,
                "task": getattr(task_env, "task_name", None),
                "run_id": run_id,
                "in_progress": in_progress,
                "instruction": instruction,
                "llm_calls": getattr(policy, "calls", 0) if policy is not None else 0,
                "termination_reason": termination_reason,
                "failure_kind": failure_kind,
                "error_message": error_message,
                "official_success": official_success,
                "turns": turns or [],
                "transcript": (
                    policy.transcript() if policy is not None and hasattr(policy, "transcript") else []
                ),
            },
            secrets,
        )
        _write_json_atomically(path, result)
        return
    policy_config = policy.audit_config()
    layout_id = policy_config.get("scene", {}).get("init_seed")
    result = _sanitize_for_transcript(
        {
            "schema_version": SCHEMA_VERSION,
            "task": getattr(task_env, "task_name", None),
            "run_id": run_id,
            "layout_id": layout_id,
            "in_progress": in_progress,
            "instruction": instruction,
            "llm_calls": policy.calls,
            "hindsight": policy.hindsight,
            "termination_reason": termination_reason,
            "failure_kind": failure_kind,
            "error_message": error_message,
            "official_success": official_success,
            "policy_config": policy_config,
            "turns": turns or [],
            "transcript": policy.transcript(),
        },
        secrets,
    )
    _write_json_atomically(path, result)


def _write_probe_report(
    report: Mapping[str, Any], task_env: Any, env: Mapping[str, str]
) -> Path:
    """Persist one diagnostic probe outside the scored transcript schema."""
    trace_dir = env.get("L3_INSPECT_TRACE_DIR")
    if not trace_dir:
        raise InfrastructureFailure(
            "L3_INSPECT_EMBODIMENT_PROBE=1 requires L3_INSPECT_TRACE_DIR"
        )
    run_id = env.get("ROBODOJO_RUN_ID", "l3-inspect-probe")
    path = Path(trace_dir) / run_id / "arx_x5_joint_probe.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(report)
    payload["task"] = getattr(task_env, "task_name", None)
    payload["seed"] = getattr(task_env, "seed", None)
    payload["run_id"] = run_id
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


