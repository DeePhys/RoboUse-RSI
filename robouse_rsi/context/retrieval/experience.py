"""Scope-aware lexical retrieval; no file I/O, CLI options or prompt rendering."""

import re
from copy import deepcopy

from robouse_rsi.config.memory import defaults
from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat
from robouse_rsi.context.memory.definition.query import MemoryMatch, RetrievalResult


def stem(w):
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def words(text):
    return {
        stem(w)
        for w in re.findall(r"[a-z][a-z-]{2,}", text.lower())
        if w not in set(defaults()["stop_words"].split())
    }


def _indexed(entry):
    if entry.content.schema != "experience/v1":
        raise UnsupportedMemoryFormat(f"Expected experience/v1: {entry.content.schema}")
    metadata = entry.content.data["metadata"]
    body = entry.content.data["body"]
    head = words(
        " ".join(str(metadata.get(k, "")) for k in ("title", "applies_when", "symptom", "kind"))
    )
    return entry, head, words(body[:1200]), metadata


def visible_entries(entries, query):
    fixtures = {stem(w) for w in defaults()["fixtures"].split()}
    transport = {stem(w) for w in defaults()["transport"].split()}
    result, seen = [], set()
    for entry in entries:
        if entry.scope not in query.scopes or (entry.scope, entry.id) in seen:
            continue
        _, head, _, _ = _indexed(entry)
        mechanism, pnp = bool(head & fixtures), bool(head & transport)
        if query.kind == "pnp" and mechanism and not pnp:
            continue
        if query.kind == "mech" and pnp and not mechanism:
            continue
        result.append(deepcopy(entry))
        seen.add((entry.scope, entry.id))
    return tuple(result)


def retrieve(entries, query):
    if query.limit == 0:
        return RetrievalResult(query, ())
    iw, sw = words(query.instruction), words(query.situation)
    if query.kind == "pnp":
        iw -= {stem(w) for w in defaults()["locations"].split()}
    candidates = [_indexed(e) for e in visible_entries(entries, query)]

    def score(row, wi, ws):
        _, head, body, metadata = row
        return (
            wi * len(iw & head)
            + 0.5 * wi * len(iw & body)
            + ws * len(sw & head)
            + 0.3 * ws * len(sw & body)
            + defaults()["confidence_bonus"].get(metadata.get("confidence"), 0)
        )

    task = sorted((r for r in candidates if iw & (r[1] | r[2])), key=lambda r: -score(r, 3, 1))
    picked, seen = [], set()

    def add(rows, count, wi, ws, reason):
        added = 0
        for row in rows:
            if added >= count or len(picked) >= query.limit:
                break
            entry = row[0]
            identity = (entry.scope, entry.id)
            if identity not in seen:
                picked.append(MemoryMatch(deepcopy(entry), score(row, wi, ws), reason))
                seen.add(identity)
                added += 1

    add(task, query.task_slots, 3, 1, "instruction")
    primitives = sorted(
        (r for r in candidates if r[3]["kind"] in ("primitive", "infra") and sw & (r[1] | r[2])),
        key=lambda r: -score(r, 0.5, 1),
    )
    add(primitives, query.primitive_slots, 0.5, 1, "primitive")
    situation = sorted(
        (r for r in candidates if len(sw & r[1]) + len(sw & r[2]) >= 2),
        key=lambda r: -score(r, 0.5, 1),
    )
    add(situation, query.limit, 0.5, 1, "situation")
    return RetrievalResult(query, tuple(picked))
