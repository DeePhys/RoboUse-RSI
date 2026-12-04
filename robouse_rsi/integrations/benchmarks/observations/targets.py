from collections.abc import Mapping
from typing import Any

import numpy as np


def target_object_name(env: Any, anchor: Mapping[str, Any]) -> str | None:
    """Find the target name in the anchor, episode metadata, or native object.

    These sources are optional and use different schemas; return None when
    none supplies a label.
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

    This is privileged simulator state, returned only under the oracle key.
    """
    body_ids = getattr(env, "obj_body_id", {})
    if not isinstance(body_ids, Mapping) or "obj" not in body_ids:
        return None
    try:
        position = np.asarray(env.sim.data.body_xpos[int(body_ids["obj"])], dtype=np.float64)
    except (AttributeError, IndexError, TypeError, ValueError):
        return None
    return [float(v) for v in position]
