"""Storage-layout-aware readers; legacy journals remain read compatible."""

import json
from pathlib import Path

from robouse_rsi.core.recording.format import LAYOUT, unpack_interaction


def interaction_paths(directory, category=None):
    from robouse_rsi.core.recording import CATEGORIES

    directory = Path(directory)
    for name in [category] if category else sorted(CATEGORIES):
        yield from sorted((directory / name).glob("*.json"))
        yield from sorted((directory / "diagnostics").glob(f"{name}-*.json"))


def read_episode_events(directory, *, category=None, storage=None, live=False):
    from robouse_rsi.core.recording import CATEGORIES
    from robouse_rsi.evaluation.records.records import read_rows

    if storage not in (None, LAYOUT):
        raise ValueError("Unsupported experiment storage layout")
    directory = Path(directory)
    rows = []
    if storage == LAYOUT:
        for path in interaction_paths(directory, category):
            rows.extend(read_interaction(path))
    else:
        for name in [category] if category else sorted(CATEGORIES):
            path = directory / f"{name}.jsonl"
            if path.exists():
                rows.extend(read_rows(path, live=live))
    return sorted(rows, key=lambda row: row["sequence"])


def read_interaction(path):
    path = Path(path)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Interaction files cannot be symbolic links")
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("format") == "vlm-dialogue-v1":
        from robouse_rsi.evaluation.records.training_records import dialogue_events

        return dialogue_events(document)
    if document.get("format") == "robot-trajectory-v1":
        from robouse_rsi.evaluation.records.training_records import robot_events

        return robot_events(document)
    if document.get("format") == "diagnostics-v1":
        return document["events"]
    return unpack_interaction(document)
