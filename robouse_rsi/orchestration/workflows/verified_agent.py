"""Post-action verification with bounded local recovery.

Source: EMERGE-Policy d6d0a2e2016ce363be8a9c5352c849a161291aef,
Emerge/agent/loop.py and subagents/task_verification/agent.py (Apache-2.0).
RoboUse-RSI adaptation: synchronous verified feedback and bounded local recovery.
"""

from dataclasses import replace

from robouse_rsi.core.decisions import Decision
from robouse_rsi.core.workflows import AgentRunResult
from robouse_rsi.evaluation.interfaces import validate_assessment


class VerifiedAgentWorkflow:
    context_kind = "agent"
    requires_verification = True

    def __init__(self):
        self.verifier = None
        self.failures = 0
        self.verifications = []
        self.last_verification = None
        self.verified_call_ids = []
        self.verified_step = None

    def configure_verification(self, verifier, *, skills="", max_recoveries=2):
        if type(max_recoveries) is not int or max_recoveries < 0:
            raise ValueError("max_recoveries must be nonnegative")
        self.verifier = verifier
        self.skills = skills
        self.max_recoveries = max_recoveries

    def prepare_decision(self, request, options):
        if self.verifier is None:
            raise RuntimeError("Verification service is not configured")
        effects = {c.name: c.effect for c in request.capabilities}
        calls = [
            f.call.id for f in request.feedback if effects.get(f.call.name) in ("motion", "policy")
        ]
        if calls:
            verification = validate_assessment(self.verifier.verify(request, **options))
            self.verifications.append(verification)
            self.last_verification = verification
            self.verified_call_ids = calls
            self.verified_step = request.observation.step
            self.failures = self.failures + 1 if verification["verdict"] != "passed" else 0
            if self.failures > self.max_recoveries:
                return Decision("finish", result={"message": "Local recovery budget exhausted"})
        return replace(
            request,
            trigger={
                **request.trigger,
                "verification": {
                    "result": self.last_verification,
                    "fresh": bool(calls),
                    "verified_call_ids": self.verified_call_ids,
                    "verified_step": self.verified_step,
                    "consecutive_recoveries": self.failures,
                    "skills": self.skills,
                    "instruction": "Coordinate operational tools. After failed/unknown verification, "
                    "repair locally using current feedback before continuing the plan. "
                    "A retained result refers only to its verified calls and step; "
                    "read-only plan operations do not erase it or verify a new subgoal.",
                },
            },
        )

    def run(self, context):
        if self.verifier is None:
            raise RuntimeError("Verification service is not configured")
        self.failures = 0
        self.verifications = []
        self.last_verification = None
        self.verified_call_ids = []
        self.verified_step = None
        while True:
            decision = context.decide(prepare=self.prepare_decision)
            if isinstance(decision, AgentRunResult):
                return decision
            result = context.execute(decision)
            if result is not None:
                return result
