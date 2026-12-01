"""Normalize approved worked examples for selection and context rendering."""

from copy import deepcopy
from pathlib import Path

from robouse_rsi.context.memory.definition.query import MemoryEntry, MemoryScope
from robouse_rsi.context.memory.definition.unit import TypedContent


def load_example(directory, notes, task, family, kind):
    if notes.get("approved") is not True:
        raise ValueError("Only approved examples can enter model context")
    path = Path(directory).resolve()
    return MemoryEntry(
        str(path),
        MemoryScope("task", task),
        TypedContent(
            "demonstration/v1",
            {
                "notes": deepcopy(notes),
                "body": (path / "exemplar.txt").read_text(encoding="utf-8"),
                "family": family,
                "kind": kind,
            },
        ),
        str(path),
    )


def load_examples(bank):
    """Read the approved catalog once; retrieval never reopens files per candidate."""
    import json

    entries = []
    for folder in sorted(Path(bank).glob("*/*/*")):
        if not folder.is_dir():
            continue
        try:
            notes = json.loads((folder / "notes.json").read_text())
            raw = json.loads((folder / "raw.json").read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(notes, dict) or not isinstance(raw, dict):
            continue
        if notes.get("approved") is True and (folder / "exemplar.txt").is_file():
            entries.append(
                load_example(
                    folder,
                    notes,
                    folder.parent.name,
                    folder.parent.parent.name,
                    raw.get("kind", "repair"),
                )
            )
    return tuple(entries)
