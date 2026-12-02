"""Normalize approved worked examples for selection and context rendering."""

import re
from copy import deepcopy
from pathlib import Path

from robouse_rsi.context.memory.definition.query import MemoryEntry, MemoryScope
from robouse_rsi.context.memory.definition.unit import TypedContent

_IMAGE_MARKER = re.compile(r"\[\[IMAGE:([^\]]+)\]\]")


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


def resolve_example_images(selected, root):
    """Resolve and validate image attachments on selected, caller-owned example copies."""
    from PIL import Image

    validated_images = set()
    for entry in selected:
        body = entry.content.data["body"]
        if not _IMAGE_MARKER.search(body):
            raise ValueError(f"Supervision example has no image evidence: {entry.source}")

        def resolve_image(match, source=entry.source):
            image_path = Path(match.group(1)).expanduser()
            image_path = (image_path if image_path.is_absolute() else root / image_path).resolve()
            if not image_path.is_file():
                raise ValueError(
                    f"Missing supervision example image: {image_path} (example {source})"
                )
            if image_path not in validated_images:
                try:
                    with Image.open(image_path) as image:
                        image.verify()
                except (OSError, ValueError) as exc:
                    raise ValueError(f"Invalid supervision example image: {image_path}") from exc
                validated_images.add(image_path)
            return f"[[IMAGE:{image_path}]]"

        entry.content.data["body"] = _IMAGE_MARKER.sub(resolve_image, body)
    return selected
