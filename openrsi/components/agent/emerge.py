"""EMERGE coordination adapted to injected OpenRSI decision services.

Source: EMERGE-Policy d6d0a2e2016ce363be8a9c5352c849a161291aef,
Emerge/agent/loop.py and subagents/task_verification/agent.py (Apache-2.0).
OpenRSI adaptation: synchronous verified feedback and bounded local recovery.
"""

from dataclasses import replace
from pathlib import Path

from openrsi.components.agent.model_agent import ModelAgent, StructuredAgent
from openrsi.components.context.decision import decision_payload
from openrsi.core.decisions import Decision


class EmergeAgent:
    def __init__(self, planner, verifier, policy, *, skills="", max_recoveries=2):
        if type(max_recoveries) is not int or max_recoveries < 0:
            raise ValueError("max_recoveries must be nonnegative")
        self.planner = ModelAgent(planner, policy)
        self.verifier = StructuredAgent(verifier)
        self.policy = policy
        self.max_recoveries = max_recoveries
        self.failures = 0
        self.verifications = []
        self.skills = skills

    def decide(self, request, **options):
        verification = None
        effects = {c.name: c.effect for c in request.capabilities}
        if any(effects.get(f.call.name) in ("motion", "policy") for f in request.feedback):
            payload = decision_payload(request, self.policy)
            payload["prompt"] = (
                "Verify the last executed subgoal from current sensor evidence and feedback. "
                "Return passed, failed, or unknown; unknown is not success. Explain visible evidence.\n"
                + payload["prompt"]
            )
            payload["schema"] = {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "verdict": {"enum": ["passed", "failed", "unknown"]},
                    "reason": {"type": "string"},
                },
                "required": ["verdict", "reason"],
            }
            # Keep verifier output separate from planner artifacts.
            verify_options = dict(options)
            if "directory" in verify_options:
                verify_options["directory"] = str(
                    Path(verify_options["directory"]).with_name(
                        Path(verify_options["directory"]).name + "-verification"
                    )
                )
            verification = dict(self.verifier.decide(payload, **verify_options).result)
            self.verifications.append(verification)
            self.failures = self.failures + 1 if verification["verdict"] != "passed" else 0
            if self.failures > self.max_recoveries:
                return Decision(
                    "finish", result={"message": "EMERGE local recovery budget exhausted"}
                )
        trigger = {
            **request.trigger,
            "emerge": {
                "verification": verification,
                "consecutive_recoveries": self.failures,
                "skills": self.skills,
                "instruction": "Coordinate operational tools. After failed/unknown verification, "
                "repair locally using current feedback before continuing the plan.",
            },
        }
        return self.planner.decide(replace(request, trigger=trigger), **options)
