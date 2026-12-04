import json
import re

from robouse_rsi.core.recording.format import LAYOUT


def label(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_")[:64] or "record"


def interaction_name(number, operation):
    return f"{number:06d}-{label(operation)}.json"


def interaction_index(directory):
    index_path = directory / ".recording-index"
    if index_path.exists():
        return json.loads(index_path.read_text())
    operations = {}
    count = 0
    highest_number = 0
    for path in directory.glob("*.json"):
        document = json.loads(path.read_text())
        if document.get("format") != LAYOUT:
            continue
        count += 1
        match = re.match(r"^(\d+)-", path.name)
        if match:
            highest_number = max(highest_number, int(match[1]))
        operation = document["events"][0].get("operation_id")
        if operation:
            operations[operation] = path.name
    return {"next": max(count, highest_number) + 1, "operations": operations}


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
