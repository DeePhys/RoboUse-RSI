"""Validate optional persistent planning and world-model service bindings."""


def validate_planning(settings, bindings):
    if not isinstance(settings, dict) or set(settings) - {"max_depth", "imagination"}:
        raise ValueError("Unknown planning settings")
    depth = settings.get("max_depth", 16)
    if type(depth) is not int or not 1 <= depth <= 100:
        raise ValueError("max_depth must be in [1, 100]")
    if "imagination" not in settings:
        return
    spec = settings["imagination"]
    if not isinstance(spec, dict) or set(spec) != {
        "predictor_role",
        "predictor_operation",
        "scorer_role",
        "scorer_operation",
        "max_candidates",
    }:
        raise ValueError(
            "Imagination needs predictor/scorer roles and operations, and max_candidates"
        )
    if type(spec["max_candidates"]) is not int or not 1 <= spec["max_candidates"] <= 32:
        raise ValueError("max_candidates must be in [1, 32]")
    for prefix in ("predictor", "scorer"):
        role, operation = spec[prefix + "_role"], spec[prefix + "_operation"]
        if role not in bindings or operation not in bindings[role].operations:
            raise ValueError("Imagination service operation is not bound")
