"""Atomic updates to canonical interactions; caller holds the run lock."""

from robouse_rsi.core.recording_format import pack_interaction
from robouse_rsi.evaluation.records.interaction_records import read_interaction
from robouse_rsi.runtime.recording.names import interaction_index, interaction_name


def write_interaction(directory, row, write_json):
    category = directory / row["category"]
    index = interaction_index(category)
    operation = row.get("operation_id")
    name = index["operations"].get(operation) if operation else None
    if name is None:
        name = interaction_name(index["next"], row["data"].get("operation", row["event"]))
        index["next"] += 1
        if operation:
            index["operations"][operation] = name
        # Reserve before writing: interrupted writers cannot reuse a number.
        write_json(category / ".recording-index", index)
    path = category / name
    rows = read_interaction(path) if path.exists() else []
    rows.append(row)
    write_json(path, pack_interaction(rows))
