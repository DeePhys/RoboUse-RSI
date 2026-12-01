"""Select from an already loaded example catalog; no I/O or prompt rendering."""

import re
from copy import deepcopy

from robouse_rsi.config.memory import defaults
from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat


def group(task):
    if task in defaults()["task_groups"]:
        return defaults()["task_groups"][task]
    if task.islower() and "_" in task:
        return "pnp_rt"
    if task.startswith("PnP"):
        return "pnp"
    if task.startswith("Coffee") and "Mug" in task:
        return "mug"
    if re.match(r"(Open|Close)", task):
        return "door"
    return "switch"


def pick(family, task, n, *, examples):
    """Alternate repair/pass examples, preferring the same task over group fallback."""
    if type(n) is not int or n < 0:
        raise ValueError("Example count must be a nonnegative integer")
    for entry in examples:
        if entry.content.schema != "demonstration/v1":
            raise UnsupportedMemoryFormat("Example retrieval requires demonstration/v1")
    catalog = [entry for entry in examples if entry.content.data["notes"].get("approved") is True]
    other = (
        "" if family in ("robotwin", "robodojo") else ("pi05" if family == "cosmos" else "cosmos")
    )
    families = (family, other) if other else (family,)
    chain = [(fam, level) for level in ("task", "group", "family") for fam in families]
    picks, seen = [], set()

    def candidates(fam, level, kind):
        return [
            entry
            for entry in catalog
            if entry.id not in seen
            and entry.content.data["family"] == fam
            and entry.content.data["kind"] == kind
            and (level != "task" or entry.scope.key == task)
            and (level != "group" or group(entry.scope.key) == group(task))
        ]

    for slot in range(n):
        want = "repair" if slot % 2 == 0 else "pass"
        if (
            want == "repair"
            and not any(candidates(fam, "task", "repair") for fam in families)
            and any(candidates(fam, "task", "pass") for fam in families)
        ):
            want = "pass"
        chosen = None
        for kind in (want, "pass" if want == "repair" else "repair"):
            for fam, level in chain:
                available = candidates(fam, level, kind)
                if available:
                    chosen = available[0]
                    break
            if chosen:
                break
        if chosen is None:
            break
        seen.add(chosen.id)
        picks.append(deepcopy(chosen))
    return tuple(picks)
