"""Policy-backed skills with injectable, public-observation stopping criteria."""

from openrsi.components.actions.grasp_stop import LiftGraspStop
from openrsi.components.tools.experience import object_schema
from openrsi.config.policy_skill import validate_skill
from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.core.types import ActionChunk


def register_policy_skill(registry, robot, definition):
    validate_skill(definition, robot.policies)
    maximum = definition.get("max_chunks", 8)

    def execute(arguments, context):
        binding = robot.policies[definition["policy"]]
        stop_settings = dict(definition.get("stop") or {})
        for public, parameter in definition.get("stop_parameters", {}).items():
            if public in arguments:
                stop_settings[parameter] = arguments[public]
        # A zero closed threshold explicitly disables the grasp heuristic.
        stop = (
            LiftGraspStop(**stop_settings)
            if stop_settings and stop_settings.get("closed", 0.55) > 0
            else None
        )
        if stop is not None:
            stop.update(robot.observe())
        instruction = arguments.get("prompt") or robot.observe().instruction
        chunks, executed, detected, status = 0, 0, False, "completed"
        reason = "chunk_budget"
        budget = definition.get("max_steps", 1000)
        binding.reset()
        try:
            for _ in range(arguments.get("max_chunks", definition.get("default_chunks", maximum))):
                if context.cancelled() or robot.done():
                    status = "cancelled" if context.cancelled() else "interrupted"
                    reason = "cancelled" if context.cancelled() else "environment_terminal"
                    break
                chunk = binding.predict(robot.observe(), instruction)
                if not isinstance(chunk, ActionChunk) or not chunk.actions:
                    raise ValueError("Policy returned an empty skill action chunk")
                chunks += 1
                context.record(
                    {
                        "kind": "proposal",
                        "instruction": instruction,
                        "requested": len(chunk.actions),
                    }
                )
                for action in chunk.actions:
                    if executed >= budget:
                        reason = "step_budget"
                        break
                    outcome = robot._execute(
                        ActionChunk((action,), source=definition["policy"]), context
                    )
                    executed += outcome.executed_steps
                    status = outcome.status
                    if definition.get("check_every", "action") == "action":
                        detected = stop.update(robot.observe()) if stop is not None else False
                    if detected or status != "completed":
                        break
                if definition.get("check_every", "action") == "chunk":
                    detected = stop.update(robot.observe()) if stop is not None else False
                if detected:
                    reason = "grasp_heuristic"
                    break
                if executed >= budget or status != "completed":
                    reason = (
                        "step_budget"
                        if executed >= budget
                        else "environment_terminal"
                        if robot.done()
                        else "controller_or_environment_interruption"
                    )
                    break
            task_success = (
                bool(robot.codec.result(robot.environment).success) if robot.done() else False
            )
            return ToolOutcome(
                status,
                executed,
                {
                    "instruction": instruction,
                    "chunks_used": chunks,
                    "stop_reason": reason,
                    "success": detected or task_success,
                    "task_success": task_success,
                    **(stop.evidence() if stop is not None else {"grasp_detected": False}),
                },
            )
        finally:
            binding.reset()

    registry.register(
        Capability(
            definition["name"],
            definition.get(
                "description",
                "Use a VLA to grasp; stop after descent, lift and gripper closure. Verify the grasp visually before transport.",
            ),
            object_schema(
                {
                    **{
                        name: {
                            "type": "number",
                            "minimum": 0 if parameter in ("closed", "opened") else 1e-9,
                        }
                        for name, parameter in definition.get("stop_parameters", {}).items()
                    },
                    "prompt": {"type": "string", "minLength": 1},
                    "max_chunks": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": maximum,
                        "default": definition.get("default_chunks", maximum),
                    },
                }
            ),
            "policy",
        ),
        execute,
    )
