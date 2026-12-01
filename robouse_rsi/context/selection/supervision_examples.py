"""Prepare Spotter worked examples through the existing memory ingestion/selection layers.

Selection follows the migrated Spotter order, including its benchmark separation.
Unlike the legacy optional CLI block, an explicitly requested count is mandatory.
Rendering and attachment numbering remain the responsibility of context.
"""

import re
from pathlib import Path

from robouse_rsi.context.memory.ingestion.examples import load_examples
from robouse_rsi.context.selection.fewshot_select import pick

_IMAGE_MARKER = re.compile(r"\[\[IMAGE:([^\]]+)\]\]")
_FAMILIES = frozenset(("pi05", "cosmos", "robotwin", "robodojo"))


def load_supervision_examples(bank, *, family, task, count=1):
    """Return exactly ``count`` approved examples with verified absolute image paths.

    Relative image paths in released Spotter banks are rooted at the bank, not
    the example directory. Source IDs, task/family labels and approval notes are
    retained. Missing examples or pictures fail before a model is called.
    """
    if type(count) is not int or count < 0:
        raise ValueError("Example count must be a nonnegative integer")
    if family not in _FAMILIES:
        raise ValueError(f"Unsupported supervision example family: {family}")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("A task is required to select supervision examples")
    if count == 0:
        return ()
    root = Path(bank).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Missing supervision example bank: {root}")
    selected = pick(family, task, count, examples=load_examples(root))
    if len(selected) != count:
        raise ValueError(
            f"Requested {count} approved supervision example(s) for {family}/{task}, "
            f"but found {len(selected)} in {root}; refusing to run with fewer examples"
        )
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

        # pick() returns independent copies, so normalization cannot change the catalog.
        entry.content.data["body"] = _IMAGE_MARKER.sub(resolve_image, body)
    return selected
