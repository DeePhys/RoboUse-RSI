import re
from copy import deepcopy

from robouse_rsi.config.context.memory import defaults
from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat
from robouse_rsi.context.memory.definition.query import MemoryMatch, RetrievalResult


def stem(word):
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > 4 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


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
    instruction_words = words(query.instruction)
    situation_words = words(query.situation)
    if query.kind == "pnp":
        instruction_words -= {stem(word) for word in defaults()["locations"].split()}
    candidates = [_indexed(e) for e in visible_entries(entries, query)]

    def score(row, instruction_weight, situation_weight):
        _, head, body, metadata = row
        return (
            instruction_weight * len(instruction_words & head)
            + 0.5 * instruction_weight * len(instruction_words & body)
            + situation_weight * len(situation_words & head)
            + 0.3 * situation_weight * len(situation_words & body)
            + defaults()["confidence_bonus"].get(metadata.get("confidence"), 0)
        )

    task_matches = sorted(
        (row for row in candidates if instruction_words & (row[1] | row[2])),
        key=lambda row: -score(row, 3, 1),
    )
    picked = []
    seen = set()

    def add(rows, count, instruction_weight, situation_weight, reason):
        added = 0
        for row in rows:
            if added >= count or len(picked) >= query.limit:
                break
            entry = row[0]
            identity = (entry.scope, entry.id)
            if identity not in seen:
                picked.append(
                    MemoryMatch(
                        deepcopy(entry), score(row, instruction_weight, situation_weight), reason
                    )
                )
                seen.add(identity)
                added += 1

    add(task_matches, query.task_slots, 3, 1, "instruction")
    primitives = sorted(
        (
            row
            for row in candidates
            if row[3]["kind"] in ("primitive", "infra") and situation_words & (row[1] | row[2])
        ),
        key=lambda row: -score(row, 0.5, 1),
    )
    add(primitives, query.primitive_slots, 0.5, 1, "primitive")
    situation = sorted(
        (
            row
            for row in candidates
            if len(situation_words & row[1]) + len(situation_words & row[2]) >= 2
        ),
        key=lambda row: -score(row, 0.5, 1),
    )
    add(situation, query.limit, 0.5, 1, "situation")
    return RetrievalResult(query, tuple(picked))
