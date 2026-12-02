"""Spotter review examples and task-family fallback order."""

import re
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.memory import defaults
from robouse_rsi.context.memory.definition.protocol import UnsupportedMemoryFormat
from robouse_rsi.context.memory.ingestion.examples import load_examples, resolve_example_images

_FAMILIES = frozenset(("pi05", "cosmos", "robotwin", "robodojo"))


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


def load_supervision_examples(bank, *, family, task, count=1):
    """Return exactly ``count`` approved examples with verified absolute image paths.

    Relative image paths in released Spotter banks are rooted at the bank, not
    the example directory. Source IDs, task/family labels and approval notes are
    retained. Missing examples or pictures fail before a model is called.
    """
    if type(count) is not int or count < 0:
        raise ValueError("Example count must be a nonnegative integer")
    if family not in _FAMILIES:
        raise ValueError(f"Unsupported supervision example family: {family}")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("A task is required to select supervision examples")
    if count == 0:
        return ()
    root = Path(bank).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Missing supervision example bank: {root}")
    selected = pick(family, task, count, examples=load_examples(root))
    if len(selected) != count:
        raise ValueError(
            f"Requested {count} approved supervision example(s) for {family}/{task}, "
            f"but found {len(selected)} in {root}; refusing to run with fewer examples"
        )
    return resolve_example_images(selected, root)
