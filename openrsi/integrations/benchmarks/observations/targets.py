"""Privileged native object queries for scoring and recovery records."""

from collections.abc import Mapping
from typing import Any

import numpy as np


def target_object_name(env: Any, anchor: Mapping[str, Any]) -> str | None:
    """Best-effort human-readable name of the task's target object ("obj").

    INTERFACE GUESS, flagged: nothing in this repo reads an object's display name
    (the collectors only ever key objects by the internal handle ``"obj"`` --
    ``benchmark/rollouts/run_remote_robocasa_collect.py::_grasped_object_names`` and
    ``_target_object_eef_distance``). So this tries, in order: the anchor record's
    own ``object_name``-ish fields, RoboCasa's episode meta ``object_cfgs`` entry
    whose ``name`` is ``"obj"`` (its ``info.cat`` is the category string RoboCasa
    builds the instruction from), and finally ``env.objects["obj"].name``. Returns
    None rather than inventing a label.
    """
    for key in ("object_name", "target_object", "object_category"):
        value = anchor.get(key)
        if isinstance(value, str) and value:
            return value
    try:
        ep_meta = env.get_ep_meta()
        for cfg in ep_meta.get("object_cfgs", ()) or ():
            if str(cfg.get("name")) != "obj":
                continue
            info = cfg.get("info") or {}
            for candidate in (info.get("cat"), cfg.get("category"), cfg.get("name")):
                if isinstance(candidate, str) and candidate:
                    return candidate
    except Exception:
        pass
    try:
        return str(env.objects["obj"].name)
    except Exception:
        return None


def target_object_xyz(env: Any) -> list[float] | None:
    """World xyz of the target object's body, or None when the task has no "obj".

    Same lookup ``benchmark/rollouts/run_remote_robocasa_collect.py::_target_object_eef_distance``
    uses (``env.obj_body_id["obj"]`` -> ``sim.data.body_xpos``). PRIVILEGED: only
    ever returned under the oracle key, never when oracle masking is on.
    """
    body_ids = getattr(env, "obj_body_id", {})
    if not isinstance(body_ids, Mapping) or "obj" not in body_ids:
        return None
    try:
        position = np.asarray(env.sim.data.body_xpos[int(body_ids["obj"])], dtype=np.float64)
    except (AttributeError, IndexError, TypeError, ValueError):
        return None
    return [float(v) for v in position]
