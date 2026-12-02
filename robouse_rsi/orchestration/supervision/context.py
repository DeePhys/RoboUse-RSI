"""Render a review of already selected, time-indexed evidence."""

import json
from copy import deepcopy

from robouse_rsi.config.context import ReviewPresentation, context_defaults
from robouse_rsi.config.control.supervision import REPAIR_LIMITS
from robouse_rsi.core.model_input import GenerationInput
from robouse_rsi.evaluation.detection.window_review import SCREEN_SCHEMA
from robouse_rsi.orchestration.recovery.planning.window_review import judgment_schema


def review_payload(
    snapshot,
    history,
    *,
    role,
    risk_threshold,
    presentation=ReviewPresentation(),
    trigger=None,
    verification=False,
    past_reviews=(),
    examples=None,
) -> GenerationInput:
    if role not in ("screen", "judge"):
        raise ValueError("Review role must be screen or judge")
    if type(risk_threshold) is not int or not 0 <= risk_threshold <= 10:
        raise ValueError("Risk threshold must be an integer in 0..10")
    templates = (
        presentation.templates
        if presentation.templates is not None
        else context_defaults()["review"]
    )
    values = {
        "executor_description": presentation.executor_description,
        "return_target": presentation.return_target,
        "risk_threshold": risk_threshold,
        "max_primitives": REPAIR_LIMITS.max_primitives,
        "translation_bound": REPAIR_LIMITS.translation_bound,
        "rotation_bound": REPAIR_LIMITS.rotation_bound,
    }
    prompt = templates["common"].format(**values) + templates[role].format(**values)
    if role == "judge" and not verification and templates.get("repair"):
        prompt += templates["repair"].format(**values)
    if verification:
        if role != "judge":
            raise ValueError("Post-repair verification requires a judge")
        prompt += templates["verification"]
    images = list((examples or {}).get("images", ()))
    if examples:
        prompt = prompt.replace(
            "No success oracle, hidden object state, or reference trajectory is available.",
            "No live success oracle or hidden object state is available. "
            "Worked examples are from separate episodes, not the current scene.",
        )
        prompt += "\n" + examples["prompt"]
    rendered_reviews = []
    for previous in past_reviews:
        previous = deepcopy(previous)
        previous["image_attachments"] = list(
            range(len(images) + 1, len(images) + len(previous["images"]) + 1)
        )
        images.extend(previous.pop("images"))
        rendered_reviews.append(previous)
    evidence = {
        "current": snapshot["metadata"],
        "recent_memory": history,
        "trigger": trigger,
        "verification": verification,
        "past_reviews": rendered_reviews,
        "current_image_attachments": list(
            range(len(images) + 1, len(images) + len(snapshot["images"]) + 1)
        ),
    }
    images.extend(snapshot["images"])
    return {
        "prompt": prompt
        + "\nImage attachment numbers below are 1-based.\n"
        + json.dumps(evidence, ensure_ascii=False),
        "images": images,
        "schema": SCREEN_SCHEMA if role == "screen" else judgment_schema(verification=verification),
    }
