"""Render a review of already selected, time-indexed evidence."""

import json

from openrsi.components.detection.window_review import SCREEN_SCHEMA
from openrsi.components.intervention.window_review import judgment_schema
from openrsi.config.context import ReviewPresentation, context_defaults
from openrsi.config.control.supervision import REPAIR_LIMITS
from openrsi.core.model_input import GenerationInput


def review_payload(
    snapshot,
    history,
    *,
    role,
    risk_threshold,
    presentation=ReviewPresentation(),
    trigger=None,
    verification=False,
) -> GenerationInput:
    if role not in ("screen", "judge"):
        raise ValueError("Review role must be screen or judge")
    if type(risk_threshold) is not int or not 0 <= risk_threshold <= 10:
        raise ValueError("Risk threshold must be an integer in 0..10")
    templates = context_defaults()["review"]
    values = {
        "executor_description": presentation.executor_description,
        "return_target": presentation.return_target,
        "risk_threshold": risk_threshold,
        "max_primitives": REPAIR_LIMITS.max_primitives,
        "translation_bound": REPAIR_LIMITS.translation_bound,
        "rotation_bound": REPAIR_LIMITS.rotation_bound,
    }
    prompt = templates["common"].format(**values) + templates[role].format(**values)
    if verification:
        if role != "judge":
            raise ValueError("Post-repair verification requires a judge")
        prompt += templates["verification"]
    evidence = {
        "current": snapshot["metadata"],
        "recent_memory": history,
        "trigger": trigger,
        "verification": verification,
    }
    return {
        "prompt": prompt + "\n" + json.dumps(evidence, ensure_ascii=False),
        "images": snapshot["images"],
        "schema": SCREEN_SCHEMA if role == "screen" else judgment_schema(verification=verification),
    }
