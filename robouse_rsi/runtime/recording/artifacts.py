"""Numbered attachments with content deduplication and cross-process allocation."""

import fcntl
import hashlib
import json
import re
from uuid import uuid4

from robouse_rsi.runtime.recording.artifact_format import artifact_file
from robouse_rsi.runtime.recording.names import artifact_name


def artifact_index(root):
    path = root / ".artifact-index.json"
    if path.exists():
        return json.loads(path.read_text())
    index = {"next": {}, "files": {}}
    for path in sorted((root / "artifacts").rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        group = relative.parent.relative_to("artifacts").as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        index["files"][f"{group}/{digest}{path.suffix}"] = relative.as_posix()
        match = re.match(r"^[a-z]+-(\d+)\.", path.name)
        number = int(match[1]) if match else index["next"].get(group, 1)
        index["next"][group] = max(index["next"].get(group, 1), number + 1)
    return index


def write_artifact(root, value, suffix, write_json, *, group=None):
    value, classified = artifact_file(value, suffix, group=group)
    digest = hashlib.sha256(value).hexdigest()
    group = classified.parent.relative_to("artifacts").as_posix()
    key = f"{group}/{digest}{classified.suffix}"
    # Separate from the event lock: encoding can happen before or inside an event.
    with (root / ".artifact.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        index = artifact_index(root)
        existing = index["files"].get(key)
        if existing and (root / existing).is_file():
            return {"artifact_ref": existing, "sha256": digest}
        number = index["next"].get(group, 1)
        while True:
            relative = classified.parent / artifact_name(group, number, classified.suffix)
            target = root / relative
            number += 1
            if not target.exists():
                break
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_bytes(value)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        index["files"][key] = relative.as_posix()
        index["next"][group] = number
        write_json(root / ".artifact-index.json", index)
        return {"artifact_ref": relative.as_posix(), "sha256": digest}
