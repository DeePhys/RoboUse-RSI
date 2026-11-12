"""Bind robot execution and bounded policy delegation to the generic tool interface."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.core.ports import EnvironmentCodec
from openrsi.core.recording import record_evidence
from openrsi.core.types import ActionChunk


@dataclass
class PolicyBinding:
    predict: Callable  # (Observation, instruction) -> ActionChunk
    reset: Callable = lambda: None


class RobotCapabilities:
    """Caller owns environment/codec. The same thread executes every motion tool."""

    def __init__(self, environment, codec: EnvironmentCodec, *, policies=None):
        self.environment, self.codec = environment, codec
        self.policies = dict(policies or {})
        self.execution_observer = None

    def observe(self):
        return self.codec.observe(self.environment)

    def done(self):
        return self.codec.episode_done(self.environment)

    def _execute(self, chunk, context, *, record_chunk=True):
        chunk_id = uuid4().hex
        if record_chunk:
            record_evidence(
                "runtime",
                "action_chunk.started",
                chunk_id=chunk_id,
                requested_steps=len(chunk.actions),
            )
        executed = 0
        status = "completed"
        monitor_error = None
        for action in chunk.actions:
            if context.cancelled():
                status = "cancelled"
                break
            if self.done():
                status = "interrupted"
                break
            before = self.observe()
            receipt = self.codec.execute(
                self.environment,
                ActionChunk((action,), source=chunk.source, execution_note=chunk.execution_note),
            )
            after = self.observe()
            if receipt.executed != after.step - before.step or receipt.executed not in (0, 1):
                raise ValueError("Controller receipt does not match actual control step")
            context.record(
                {
                    "start": before.step,
                    "end": after.step,
                    "action": action,
                    "receipt": receipt,
                    "observation_after": after,
                }
            )
            executed += receipt.executed
            if self.execution_observer is not None and receipt.executed:
                try:
                    proceed = self.execution_observer(before, after, action)
                except Exception as exc:
                    # A monitor transport failure cannot cause the remaining
                    # controls to execute without observation. The real action
                    # and receipt above remain recorded before stopping.
                    proceed = False
                    monitor_error = f"{type(exc).__name__}: {exc}"
                    record_evidence("runtime", "execution.monitor.failed", error=monitor_error)
                if not proceed:
                    status = "interrupted"
                    break
            if receipt.status != "completed" or receipt.executed == 0:
                status = "interrupted"
                break
        if record_chunk:
            record_evidence(
                "runtime",
                "action_chunk.finished",
                chunk_id=chunk_id,
                requested_steps=len(chunk.actions),
                executed_steps=executed,
                status=status,
            )
        return ToolOutcome(
            status,
            executed,
            {
                "requested_steps": len(chunk.actions),
                **({"monitor_error": monitor_error} if monitor_error else {}),
            },
        )

    def register_actions(self, registry, *, parameters, decode):
        def execute(arguments, context):
            chunk = decode(arguments, self.observe())
            if not isinstance(chunk, ActionChunk) or not chunk.actions:
                raise ValueError("Action decoder must return a nonempty ActionChunk")
            if hasattr(self.codec, "action_schema"):
                contract = self.codec.action_schema(self.environment)
                dimension = contract.get("action_dim")
                if dimension is not None:
                    for action in chunk.actions:
                        if (
                            "value" in action.parameters
                            and len(action.parameters["value"]) != dimension
                        ):
                            raise ValueError("Action vector dimension differs from environment")
            return self._execute(chunk, context)

        registry.register(
            Capability(
                "robot.execute_chunk", "Execute explicit robot actions.", parameters, "motion"
            ),
            execute,
        )

    def register_policy(self, registry, *, max_steps=100):
        if type(max_steps) is not int or max_steps < 1 or not self.policies:
            raise ValueError("A bounded policy capability requires policies and a positive limit")
        parameters = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "policy": {"type": "string", "enum": list(self.policies)},
                "instruction": {"type": "string", "minLength": 1},
                "max_steps": {"type": "integer", "minimum": 1, "maximum": max_steps},
            },
            "required": ["policy", "instruction", "max_steps"],
        }
        registry.register(
            Capability(
                "policy.run",
                "Delegate bounded closed-loop control to a policy; returns control afterward.",
                parameters,
                "policy",
            ),
            self.run_policy,
        )

    def run_policy(self, arguments, context):
        binding = self.policies[arguments["policy"]]
        executed, status, reason = 0, "completed", "step_budget"
        binding.reset()
        try:
            while executed < arguments["max_steps"]:
                if context.cancelled() or self.done():
                    status = "cancelled" if context.cancelled() else "interrupted"
                    reason = "cancelled" if context.cancelled() else "environment_terminal"
                    break
                chunk = binding.predict(self.observe(), arguments["instruction"])
                if not isinstance(chunk, ActionChunk) or not chunk.actions:
                    raise ValueError("Policy returned no executable action chunk")
                bounded = ActionChunk(
                    chunk.actions[: arguments["max_steps"] - executed],
                    source=arguments["policy"],
                    execution_note=chunk.execution_note,
                )
                outcome = self._execute(bounded, context)
                executed += outcome.executed_steps
                if outcome.status != "completed":
                    status, reason = outcome.status, "controller_or_environment_interruption"
                    break
            if self.done():
                reason = "environment_terminal"
            return ToolOutcome(
                status,
                executed,
                {
                    "policy": arguments["policy"],
                    "instruction": arguments["instruction"],
                    "stop_reason": reason,
                    "max_steps": arguments["max_steps"],
                },
            )
        finally:
            # Never reuse predictions generated before another tool takes control.
            binding.reset()


def register_primitive(registry, *, spec, invoke, observe):
    """Adapt a ModelAPI primitive. Observations, not claimed plan length, count steps."""
    if spec.effect not in ("motion", "read"):
        raise ValueError("Primitive capability must have motion or read effect")

    def execute(arguments, context):
        if context.cancelled():
            return ToolOutcome("cancelled", 0)
        before = observe()
        result = invoke(**arguments)
        after = observe()
        ok = (
            result.get("ok", "error" not in result and result.get("reached", True)) is True
            if spec.effect == "motion"
            else "error" not in result
        )
        return ToolOutcome(
            "completed" if ok else "interrupted", after.step - before.step, {"feedback": result}
        )

    registry.register(spec, execute)
