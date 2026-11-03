"""Atomic updates to the canonical interaction files; caller holds the run lock."""

import hashlib

from openrsi.analysis.interaction_records import read_interaction
from openrsi.core.recording_format import pack_interaction


def write_interaction(directory, row, write_json):
    # Hash only the operation identifier, never use caller-controlled text as a path.
    operation = row.get("operation_id")
    name = (
        "call-" + hashlib.sha256(operation.encode()).hexdigest()[:24]
        if operation
        else f"event-{row['sequence']:09d}"
    )
    path = directory / row["category"] / f"{name}.json"
    rows = read_interaction(path) if path.exists() else []
    rows.append(row)
    write_json(path, pack_interaction(rows))
