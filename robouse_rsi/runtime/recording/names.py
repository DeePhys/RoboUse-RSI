"""Stable, readable names allocated under the experiment writer's lock."""

import json
import re

from robouse_rsi.core.recording_format import LAYOUT


def label(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")[:64] or "record"


def interaction_name(number, operation):
    return f"{number:06d}-{label(operation)}.json"


def interaction_index(directory):
    index_path = directory / ".recording-index"
    if index_path.exists():
        return json.loads(index_path.read_text())
    index = {"next": 1, "operations": {}}
    files = []
    for path in directory.glob("*.json"):
        document = json.loads(path.read_text())
        if document.get("format") == LAYOUT:
            files.append((path, document))
    index["next"] = len(files) + 1
    for path, document in files:
        match = re.match(r"^(\d+)-", path.name)
        if match:
            index["next"] = max(index["next"], int(match[1]) + 1)
        operation = document["events"][0].get("operation_id")
        if operation:
            index["operations"][operation] = path.name
    return index


def artifact_name(group, number, suffix):
    prefix = {
        "images": "image",
        "arrays": "array",
        "json": "document",
        "code": "source",
        "text": "text",
        "text/originals": "original",
        "binary": "binary",
    }[group]
    return f"{prefix}-{number:06d}{suffix}"
