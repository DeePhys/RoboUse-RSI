"""Lossless single-file interactions, shared by recording and analysis.

Payloads live once at the top of the document. Event metadata binds its original
field names to those payloads, so readers can reconstruct the event API without
persisting another journal or a presentation copy.
"""

from __future__ import annotations

import hashlib
import json

LAYOUT = "interactions-v1"


def is_interaction_layout(manifest):
    storage = manifest.get("recording", {}).get("storage")
    if storage not in (None, LAYOUT):
        raise ValueError("Unsupported experiment storage layout")
    return storage == LAYOUT


def _conversation_fields(value, direction):
    """Return a shallow view and reversible key aliases; preserve unknown shapes."""
    if not isinstance(value, dict):
        return value, {}
    old, new = ("input", "messages") if direction == "input" else ("output", "items")
    if old not in value or new in value:
        return value, {}
    content = value[old]
    message_items = isinstance(content, list) and all(
        isinstance(item, dict) and ("role" in item or "type" in item) for item in content
    )
    markers = (
        {"instructions", "model", "tools", "reasoning"}
        if direction == "input"
        else {"id", "status", "usage"}
    )
    if not message_items and not (markers & value.keys()):
        return value, {}
    return {new if key == old else key: child for key, child in value.items()}, {new: old}


def _restore_conversation_fields(value, aliases):
    if not isinstance(value, dict) or not isinstance(aliases, dict):
        raise ValueError("Invalid conversation field aliases")
    if any(
        (source, target) not in {("messages", "input"), ("items", "output")}
        or source not in value
        or target in value
        for source, target in aliases.items()
    ):
        raise ValueError("Invalid conversation field aliases")
    return {aliases.get(key, key): child for key, child in value.items()}


def _preferred_payloads(rows):
    # Prefer the public request and returned output for the reading surface. Keep
    # adapter input separately only when it really differs from the wire request.
    adapter = next((r["data"]["input_ref"] for r in rows if "input_ref" in r["data"]), None)
    submitted = next(
        (
            r["data"].get("body", r["data"].get("request", r["data"]))
            for r in rows
            if r["event"] == "request.submitted"
        ),
        adapter,
    )
    preferred = {}
    if any("input_ref" in r["data"] or r["event"] == "request.submitted" for r in rows):
        preferred["input"] = submitted
        if adapter is not None and adapter != submitted:
            preferred["adapter_input"] = adapter
    outputs = [r["data"]["output_ref"] for r in rows if "output_ref" in r["data"]]
    if outputs:
        preferred["output"] = outputs[-1]
    return preferred


def pack_interaction(rows):
    first = rows[0]
    document = {
        "format": LAYOUT,
        "category": first["category"],
        "operation": next(
            (r["data"]["operation"] for r in rows if "operation" in r["data"]), first["event"]
        ),
        "role": next((r["role"] for r in rows if r.get("role")), None),
        "status": "recorded",
    }
    payloads = {}
    fingerprints = {}
    history = []

    def digest_of(value):
        return hashlib.sha256(
            json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()

    for name, value in _preferred_payloads(rows).items():
        digest = digest_of(value)
        payloads[name] = value
        fingerprints.setdefault(digest, name)
    for row in rows:
        kind, data = row["event"], row["data"]
        if kind.startswith("call."):
            document["status"] = {
                "call.started": "running",
                "call.completed": "completed",
                "call.failed": "failed",
            }.get(kind, document["status"])
        detail = {k: v for k, v in row.items() if k != "data"}
        detail["data"] = {}
        detail["bindings"] = {}
        if kind == "request.submitted" and "body" not in data and "request" not in data:
            digest = digest_of(data)
            if digest not in fingerprints:
                name = f"request_{len(history) + 1}"
                payloads[name] = data
                fingerprints[digest] = name
            detail["data_binding"] = fingerprints[digest]
            history.append(detail)
            continue
        for key, value in data.items():
            name = {"input_ref": "input", "output_ref": "output"}.get(key, key)
            if key == "body":
                name = "request" if kind == "request.submitted" else "response"
            if key in {
                "input_ref",
                "output_ref",
                "usage",
                "body",
                "prompt",
                "request",
                "response",
                "record",
                "payload",
            }:
                digest = digest_of(value)
                if digest in fingerprints:
                    target = fingerprints[digest]
                else:
                    target = name
                    count = 2
                    while target in payloads or target in document:
                        target = f"{name}_{count}"
                        count += 1
                    payloads[target] = value
                    fingerprints[digest] = target
                # A top-level alias is deliberately not saved: identical inputs /
                # provider bodies and outputs / provider responses are stored once.
                detail["bindings"][key] = target
            else:
                detail["data"][key] = value
        history.append(detail)
    for key in ("model", "duration_ms", "error_type"):
        values = [r["data"][key] for r in rows if key in r["data"]]
        if values:
            document[key] = values[-1]
    aliases = {}
    if first["category"] == "llm":
        for name in payloads:
            if name in {"input", "adapter_input", "request"}:
                direction = "input"
            elif name in {"output", "response"}:
                direction = "output"
            else:
                continue
            payloads[name], renamed = _conversation_fields(payloads[name], direction)
            if renamed:
                aliases[name] = renamed
    return {
        **document,
        **payloads,
        "events": history,
        **({"field_aliases": aliases} if aliases else {}),
    }


def unpack_interaction(document):
    if document.get("format") != LAYOUT:
        raise ValueError("Unsupported interaction document")
    values = dict(document)
    for name, aliases in document.get("field_aliases", {}).items():
        if (
            name not in {"input", "adapter_input", "request", "output", "response"}
            or name not in values
        ):
            raise ValueError("Invalid conversation payload alias")
        values[name] = _restore_conversation_fields(values[name], aliases)
    rows = []
    for entry in document["events"]:
        row = {k: v for k, v in entry.items() if k not in {"bindings", "data_binding"}}
        row["data"] = dict(
            values[entry["data_binding"]] if "data_binding" in entry else entry["data"]
        )
        for key, name in entry["bindings"].items():
            if (
                name in {"events", "format", "category", "operation", "role", "status"}
                or name not in document
            ):
                raise ValueError("Invalid interaction field binding")
            row["data"][key] = values[name]
        rows.append(row)
    return rows
