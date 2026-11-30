"""Benchmark-neutral screen/judge contracts for policy window supervision."""

from copy import deepcopy

from robouse_rsi.config.control.supervision import REPAIR_LIMITS

JUDGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": ["continue", "repair", "stop"]},
        "reason": {"type": "string"},
        "plan": {
            "type": "array",
            "maxItems": REPAIR_LIMITS.max_primitives,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "op": {"type": "string", "enum": ["nudge", "gripper", "rotate"]},
                    "arm": {"type": "string", "enum": ["left", "right"]},
                    "delta": {
                        "type": "array",
                        "items": {"type": "number"},
                        "minItems": 3,
                        "maxItems": 3,
                    },
                    "gripper": {"type": "string", "enum": ["hold", "open", "close"]},
                },
                "required": ["op", "arm", "delta", "gripper"],
            },
        },
    },
    "required": ["verdict", "reason", "plan"],
}


def judgment_schema(*, verification=False):
    schema = deepcopy(JUDGE_SCHEMA)
    if verification:
        schema["properties"]["verdict"]["enum"] = ["continue", "stop"]
        schema["properties"]["plan"]["maxItems"] = 0
    return schema


def validate_judgment(value, *, verification=False):
    import math

    import jsonschema

    jsonschema.validate(value, JUDGE_SCHEMA)
    plan = value["plan"]
    if (value["verdict"] == "repair") != bool(plan):
        raise ValueError("Only a repair verdict may contain a nonempty plan")
    if verification and value["verdict"] == "repair":
        raise ValueError("Verification cannot trigger another immediate repair")
    for step in plan:
        if not all(math.isfinite(v) for v in step["delta"]):
            raise ValueError("Nonfinite repair")
        norm = math.sqrt(sum(v * v for v in step["delta"]))
        bound = (
            REPAIR_LIMITS.rotation_bound
            if step["op"] == "rotate"
            else REPAIR_LIMITS.translation_bound
        )
        if norm > bound + 1e-9:
            raise ValueError("Repair exceeds primitive motion bound")
        if step["op"] == "gripper" and (norm != 0 or step["gripper"] == "hold"):
            raise ValueError("Gripper action requires open/close and zero delta")
    return value


class PlanReviewStrategy:
    """Injected reviewer proposes a bounded repair; runtime performs all actions."""

    name = "plan_review"

    def __init__(self, review, *, verification=False):
        self.review, self.verification = review, verification

    def intervene(self, request):
        from robouse_rsi.core.types import Action, ActionChunk, InterventionEvent
        from robouse_rsi.orchestration.recovery.planning.pipeline import InterventionDecision

        result = validate_judgment(self.review(request), verification=self.verification)
        verdict = result["verdict"]
        return InterventionDecision(
            status=verdict,
            action=ActionChunk(
                (Action("robot", "repair_plan", {"plan": result["plan"]}),), source="repair"
            )
            if verdict == "repair"
            else None,
            terminate=verdict == "stop",
            event=InterventionEvent(self.name, verdict, result),
        )
