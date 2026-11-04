"""Keep failed executions and empty exports out of training collections."""

import fcntl
import json
from pathlib import Path


def execution_skip_reason(result):
    status = result.get("execution", {}).get("status")
    if status in {"running", "not_started"}:
        raise ValueError("Cannot finalize a running experiment")
    if status not in {"completed", "budget_exhausted"}:
        return "execution_not_completed"
    return None


def has_samples(data):
    return data.get("llm_samples", 0) > 0 or any(
        segment.get("frames", 0) > 0 for segment in data.get("robot", [])
    )


def mark_skipped(root, manifest, reason):
    """Caller holds the run lock; preserve all source interactions and attachments."""
    from openrsi.runtime.recording import atomic_json

    if manifest.get("dataset_store"):
        raise ValueError("Ineligible dataset already published; remove its contribution first")
    manifest["recording"]["training_export"] = {"status": "skipped", "reason": reason}
    manifest["recording"].pop("finalization_error", None)
    manifest["datasets"] = {}
    atomic_json(root / "manifest.json", manifest)
    return {}


def skip_export(root, reason=None):
    """Return True when skipped, before loading dataset workers or staging files."""
    root = Path(root).resolve()
    with (root / ".recording.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = json.loads((root / "result.json").read_text())
        reason = execution_skip_reason(result) or reason
        if reason is None:
            return False
        manifest = json.loads((root / "manifest.json").read_text())
        mark_skipped(root, manifest, reason)
        return True
