"""Adapt a persistent provider tool session to the common decision interface."""

import json
from dataclasses import asdict

from robouse_rsi.context.assembly.evidence import encode_evidence
from robouse_rsi.core.decisions import Decision, ToolCall


class NativeToolAgent:
    def __init__(self, service, policy):
        self.service, self.policy = service, policy
        self.started = False
        self.delivered = set()

    def _feedback(self, feedback):
        messages = []
        for result in feedback:
            if result.call.id in self.delivered:
                continue
            evidence, images = encode_evidence(
                {
                    "outcome": {
                        "status": result.outcome.status,
                        "executed_steps": result.outcome.executed_steps,
                        "data": {k: v for k, v in result.outcome.data.items() if k != "trace_ids"},
                    },
                    "step": result.after.step,
                }
            )
            messages.append({"id": result.call.id, "evidence": evidence, "images": images})
        return messages

    def decide(self, request, **options):
        payload = {"feedback": self._feedback(request.feedback)}
        if not self.started:
            capabilities = {c.name: c for c in request.capabilities}
            if set(self.policy.allowed_tools) - capabilities.keys():
                raise ValueError("Native agent references an unbound capability")
            evidence, images = encode_evidence(
                {
                    "instruction": request.observation.instruction,
                    "trigger": request.trigger,
                }
            )
            payload["start"] = {
                "instructions": self.policy.instructions,
                "prompt": json.dumps(evidence, ensure_ascii=False, allow_nan=False),
                "images": images,
                "tools": [asdict(capabilities[name]) for name in self.policy.allowed_tools],
                "result_schema": dict(self.policy.result_schema),
                "allow_finish": self.policy.allow_finish,
            }
        self.started = True
        value = self.service.call(payload, operation="next", **options)
        self.delivered.update(item["id"] for item in payload["feedback"])
        if value["kind"] == "call":
            if value["name"] not in self.policy.allowed_tools:
                raise ValueError("Provider requested a disallowed capability")
            return Decision("call", (ToolCall(value["id"], value["name"], value["arguments"]),))
        if value["kind"] == "finish":
            return Decision("finish", result=value["result"])
        raise RuntimeError(f"Native planner failed: {value.get('error', value['kind'])}")

    def finish_session(self, feedback, *, status):
        if self.started:
            payload = {"feedback": self._feedback(feedback), "status": status}
            self.service.call(payload, operation="finish")
            self.delivered.update(item["id"] for item in payload["feedback"])
            self.started = False
