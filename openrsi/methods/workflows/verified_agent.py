"""Post-action verification with bounded local recovery.

Source: EMERGE-Policy d6d0a2e2016ce363be8a9c5352c849a161291aef,
Emerge/agent/loop.py and subagents/task_verification/agent.py (Apache-2.0).
OpenRSI adaptation: synchronous verified feedback and bounded local recovery.
"""

from dataclasses import replace

from openrsi.core.decisions import Decision
from openrsi.core.workflows import AgentRunResult


class VerifiedAgentWorkflow:
    context_kind = "agent"

    def __init__(self):
        self.verifier = None
        self.failures = 0
        self.verifications = []

    def configure_verification(self, verifier, *, skills="", max_recoveries=2):
        if type(max_recoveries) is not int or max_recoveries < 0:
            raise ValueError("max_recoveries must be nonnegative")
        self.verifier = verifier
        self.skills = skills
        self.max_recoveries = max_recoveries

    def prepare_decision(self, request, options):
        if self.verifier is None:
            raise RuntimeError("Verification service is not configured")
        verification = None
        effects = {c.name: c.effect for c in request.capabilities}
        if any(effects.get(f.call.name) in ("motion", "policy") for f in request.feedback):
            verification = self.verifier.verify(request, **options)
            self.verifications.append(verification)
            self.failures = self.failures + 1 if verification["verdict"] != "passed" else 0
            if self.failures > self.max_recoveries:
                return Decision("finish", result={"message": "Local recovery budget exhausted"})
        return replace(
            request,
            trigger={
                **request.trigger,
                "verification": {
                    "result": verification,
                    "consecutive_recoveries": self.failures,
                    "skills": self.skills,
                    "instruction": "Coordinate operational tools. After failed/unknown verification, "
                    "repair locally using current feedback before continuing the plan.",
                },
            },
        )

    def run(self, context):
        if self.verifier is None:
            raise RuntimeError("Verification service is not configured")
        self.failures = 0
        self.verifications = []
        while True:
            decision = context.decide(prepare=self.prepare_decision)
            if isinstance(decision, AgentRunResult):
                return decision
            result = context.execute(decision)
            if result is not None:
                return result
