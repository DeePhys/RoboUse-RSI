"""Keep startup failures out; recover complete executed chunks before later errors."""

import fcntl
import json
from pathlib import Path


def execution_skip_reason(result, directory=None):
    status = result.get("execution", {}).get("status")
    if status in {"running", "not_started"}:
        raise ValueError("Cannot finalize a running experiment")
    if status in {"completed", "budget_exhausted"}:
        return None
    if directory is not None:
        from robouse_rsi.evaluation.records.interaction_records import read_episode_events
        from robouse_rsi.runtime.datasets.chunks import completed_chunks
        from robouse_rsi.runtime.datasets.robot import training_frames, transitions

        directory = Path(directory)
        episodes = sorted((directory / "episodes").glob("*/result.json"))
        if not (directory / "episodes").is_dir():
            episodes = [directory / "result.json"]
        for episode in episodes:
            rows = read_episode_events(episode.parent, storage="interactions-v1")
            frames, _ = training_frames(transitions(rows), rows)
            selected, _ = completed_chunks(rows, frames)
            if selected:
                return None
    return "no_complete_execution_chunk"


def has_samples(data):
    return data.get("llm_samples", 0) > 0 or any(
        segment.get("frames", 0) > 0
        for kind in ("robot", "robot_instruction")
        for segment in data.get(kind, [])
    )


def mark_skipped(root, manifest, reason):
    """Caller holds the run lock; preserve all source interactions and attachments."""
    from robouse_rsi.utils.io.json import atomic_json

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
        reason = execution_skip_reason(result, root) or reason
        if reason is None:
            return False
        manifest = json.loads((root / "manifest.json").read_text())
        mark_skipped(root, manifest, reason)
        return True
