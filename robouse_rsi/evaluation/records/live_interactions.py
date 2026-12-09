from __future__ import annotations

import base64
import fcntl
import hashlib
import json
from contextlib import contextmanager
from functools import lru_cache

from robouse_rsi.core.recording import CATEGORIES, SCHEMA_VERSION
from robouse_rsi.core.recording.format import LAYOUT
from robouse_rsi.evaluation.records.interaction_records import interaction_paths, read_interaction


@contextmanager
def consistent_read(root):
    # Writers allocate the sequence and replace the file under the same lock.
    # A snapshot must not advance its cursor past an unseen concurrent update.
    with (root / ".recording.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        yield


@lru_cache(maxsize=32)
def _read(path, inode, size, modified):
    return read_interaction(path)


def display_files(root, identifiers, categories=None):
    from robouse_rsi.evaluation.records.live import contained

    for identifier in identifiers:
        directory = contained(root, f"episodes/{identifier}")
        checked = set()
        for category in categories or sorted(CATEGORIES):
            # interaction_paths only lists direct children of these fixed
            # directories. Validate their ancestry once per snapshot, rather
            # than resolving the same run/episode path for every interaction.
            for parent in (directory / category, directory / "diagnostics"):
                if parent not in checked:
                    contained(root, parent)
                    checked.add(parent)
            for path in interaction_paths(directory, category):
                # A linked file still needs its own target containment check;
                # read_interaction also rejects links within the run.
                if path.is_symlink():
                    contained(root, path)
                yield identifier, category, path


def read_display_rows(path, identifier, category):
    from robouse_rsi.evaluation.records.live import MAX_BATCH_BYTES

    stat = path.stat()
    if stat.st_size > MAX_BATCH_BYTES:
        raise ValueError("Interaction exceeds 8 MiB display limit; read it offline")
    rows = _read(path, stat.st_ino, stat.st_size, stat.st_mtime_ns)
    for row in rows:
        if (
            row.get("schema_version") != SCHEMA_VERSION
            or row.get("category") != category
            or row.get("episode_id") != identifier
            or type(row.get("sequence")) is not int
            or not isinstance(row.get("event_id"), str)
            or not isinstance(row.get("event"), str)
            or not isinstance(row.get("timestamp"), str)
            or not isinstance(row.get("data"), dict)
        ):
            raise ValueError("Invalid interaction event scope or schema")
    return rows


def snapshot(root, manifest, identifiers, cursor, limit):
    from robouse_rsi.evaluation.records.live import (
        MAX_BATCH_BYTES,
        MAX_BATCH_EVENTS,
        contained,
        read_json,
    )

    scope = [manifest["run_id"], identifiers]
    state = {}
    if cursor:
        try:
            state = json.loads(base64.urlsafe_b64decode(cursor))
            if not isinstance(state, dict) or state.get("format") != LAYOUT:
                raise ValueError()
            if type(state.get("sequence")) is not int or state["sequence"] < 0:
                raise ValueError()
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid interaction cursor") from exc
    primary = manifest.get("recording", {}).get("primary", "interactions")
    naming = manifest.get("recording", {}).get("file_naming")
    changed = bool(cursor) and (
        state.get("primary", "interactions") != primary or state.get("file_naming") != naming
    )
    after = state.get("sequence", 0) if state.get("scope") == scope and not changed else 0
    counts = dict.fromkeys(sorted(CATEGORIES), 0)
    candidates, errors = [], []
    source_by_id = {}
    with consistent_read(root):
        for identifier, category, path in display_files(root, identifiers):
            try:
                rows = read_display_rows(path, identifier, category)
                counts[category] += len(rows)
                rel_path = path.relative_to(root).as_posix()
                for row in rows:
                    if row["sequence"] > after:
                        candidates.append(row)
                        source_by_id[row["event_id"]] = rel_path
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append({"stream": path.relative_to(root).as_posix(), "error": str(exc)})
    candidates.sort(key=lambda row: row["sequence"])
    selected, size = [], 0
    limit = max(1, min(limit, MAX_BATCH_EVENTS))
    for row in candidates:
        length = len(json.dumps(row, ensure_ascii=False).encode())
        if selected and (size + length > MAX_BATCH_BYTES or len(selected) >= limit):
            break
        selected.append(row)
        size += length
    token = {
        "format": LAYOUT,
        "scope": scope,
        "primary": primary,
        "file_naming": naming,
        "sequence": selected[-1]["sequence"] if selected else after,
    }
    return {
        "manifest": manifest,
        "result": read_json(contained(root, "result.json"), {}),
        "episodes": [
            read_json(contained(root, f"episodes/{i}/result.json"), {"episode_id": i})
            for i in manifest["episodes"]
        ],
        "events": selected,
        "event_sources": {
            row["event_id"]: source_by_id[row["event_id"]]
            for row in selected
            if row["event_id"] in source_by_id
        },
        "run_dir": str(root),
        "counts": counts,
        "errors": errors,
        "more": len(candidates) > len(selected),
        "resets": [
            {"episode_id": identifier, "category": category}
            for identifier in identifiers
            for category in sorted(CATEGORIES)
        ]
        if changed
        else [],
        "cursor": base64.urlsafe_b64encode(json.dumps(token).encode()).decode(),
    }


def llm_window(root, identifiers, result, cursor):
    from robouse_rsi.evaluation.records.live import MAX_BATCH_BYTES, MAX_BATCH_EVENTS

    with consistent_read(root):
        files = []
        for identifier, category, path in display_files(root, identifiers, ("llm", "runtime")):
            stat = path.stat()
            files.append((stat.st_mtime_ns, identifier, category, path, stat.st_size, stat.st_ino))
        token = hashlib.sha256(
            json.dumps(
                [
                    [(str(p), t, s, inode) for t, _, _, p, s, inode in files],
                    result.get("execution"),
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        if token == cursor:
            return {"cursor": token, "unchanged": True}
        rows = []
        errors = []
        size = 0
        truncated = False
        for _, identifier, category, path, length, _ in sorted(files, reverse=True):
            try:
                data = read_display_rows(path, identifier, category)
                relevant = [r for r in data if category == "llm" or r["event"] == "tool_results"]
                if not relevant:
                    continue
                if size + length > MAX_BATCH_BYTES or len(rows) + len(relevant) > MAX_BATCH_EVENTS:
                    truncated = True
                    continue
                rows.extend(relevant)
                size += length
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append(str(exc))
    return {
        "cursor": token,
        "events": sorted(rows, key=lambda row: row["sequence"]),
        "execution": result.get("execution", {}).get("status"),
        "errors": errors,
        "truncated": truncated,
    }
