"""Plan manipulation and injected imagination services; these never move the robot."""

import math

from robouse_rsi.core.decisions import Capability, ToolOutcome


def register_planning(tools, plans, *, imagine=None, score=None, max_candidates=4):
    def schema(properties, required):
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": required,
        }

    def outcome(value):
        return ToolOutcome("completed", data=value)

    tools.register(
        Capability("plan.read", "Read the active task and recovery stack.", schema({}, [])),
        lambda a, c: outcome(plans.snapshot()),
    )
    tools.register(
        Capability(
            "plan.push",
            "Suspend the current goal and enter a task or recovery branch.",
            schema(
                {
                    "goal": {"type": "string", "minLength": 1, "maxLength": 8000},
                    "kind": {"enum": ["task", "recovery"]},
                },
                ["goal", "kind"],
            ),
        ),
        lambda a, c: outcome(plans.push(**a)),
    )
    tools.register(
        Capability(
            "plan.resolve",
            "Resolve the active branch and return to its parent. This does not declare benchmark success.",
            schema(
                {
                    "status": {"enum": ["completed", "failed", "abandoned"]},
                    "evidence": {"type": "string", "minLength": 1, "maxLength": 16000},
                },
                ["status", "evidence"],
            ),
        ),
        lambda a, c: outcome(plans.resolve(**a)),
    )
    if imagine is None:
        return
    if score is None:
        raise ValueError("Imagination requires an explicit scoring service")

    def search(arguments, context):
        evaluations = []
        for index, candidate in enumerate(arguments["candidates"]):
            if context.cancelled():
                return ToolOutcome(
                    "cancelled", data={"evaluations": evaluations, "predicted": True}
                )
            predicted = imagine(context.observation, candidate)
            if context.cancelled():
                return ToolOutcome(
                    "cancelled", data={"evaluations": evaluations, "predicted": True}
                )
            value = score(context.observation, candidate, predicted)
            if (
                not isinstance(value, dict)
                or type(value.get("score")) not in (int, float)
                or not math.isfinite(value["score"])
            ):
                raise ValueError("Imagination scorer must return a finite numeric score")
            evaluations.append(
                {
                    "candidate": index,
                    "prediction": predicted,
                    "score": value["score"],
                    "reason": value.get("reason", ""),
                }
            )
        best = max(evaluations, key=lambda item: item["score"])
        return outcome(
            {
                "predicted": True,
                "evaluations": evaluations,
                "selected_index": best["candidate"],
                "selected": arguments["candidates"][best["candidate"]],
            }
        )

    tools.register(
        Capability(
            "plan.imagine",
            "Predict and score candidate plans without executing them. Larger scores are better; results are not observed evidence.",
            schema(
                {
                    "candidates": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": max_candidates,
                        "items": {"type": "object"},
                    }
                },
                ["candidates"],
            ),
        ),
        search,
    )
