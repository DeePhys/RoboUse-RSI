"""A programmatic execution check; tool completion alone never proves task success."""


class FeedbackVerifier:
    def __init__(self, *, services, policy):
        pass

    def verify(self, request, **options):
        failures = [item.call.id for item in request.feedback if item.outcome.status != "completed"]
        if failures:
            return {"verdict": "failed", "reason": f"Uncompleted calls: {', '.join(failures)}"}
        return {
            "verdict": "unknown",
            "reason": "Execution feedback does not establish subgoal success.",
        }
