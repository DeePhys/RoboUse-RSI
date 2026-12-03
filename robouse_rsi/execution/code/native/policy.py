"""Bind Python-cell policy primitives to the shared VLA execution service.

The simulator remains on its owning thread; the bridge only exchanges executed
joint targets and public observations. No third-party method runtime is loaded.
"""

from dataclasses import replace
from uuid import uuid4

from robouse_rsi.config.runtime.services import parse_services
from robouse_rsi.core.decisions import ToolCall, ToolExecutionContext
from robouse_rsi.core.types import EpisodeResult, ExecutionReceipt
from robouse_rsi.execution.actions.capabilities import RobotCapabilities
from robouse_rsi.execution.policies.bindings import bind_policy
from robouse_rsi.execution.skills.policy import register_policy_skill
from robouse_rsi.execution.tools.capabilities import CapabilityRegistry
from robouse_rsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from robouse_rsi.integrations.benchmarks.observations.python_cells import joint_action
from robouse_rsi.runtime.services import ServiceRuntime, builtin_registry


class BridgeCodec:
    """Policy execution against acknowledged simulator steps, without a second recorder."""

    def __init__(self):
        self.observations = RoboDojoCodec()

    def observe(self, env):
        status = env.get_status()
        return replace(
            self.observations.observation(env.get_obs()),
            step=int(status.get("step", 0)),
            episode_step_limit=status.get("step_limit"),
        )

    def episode_done(self, env):
        status = env.get_status()
        return (
            env.episode_over()
            or bool(status.get("over"))
            or (
                status.get("step_limit") is not None
                and status.get("step", 0) >= status["step_limit"]
            )
        )

    def execute(self, env, chunk):
        before = self.observe(env).step
        for action in chunk.actions:
            if self.episode_done(env):
                break
            env.step(joint_action(dict(action.parameters)))
        after = self.observe(env).step
        return ExecutionReceipt(
            len(chunk.actions),
            after - before,
            "completed" if after - before == len(chunk.actions) else "episode_finished",
            final_step=after,
        )

    def result(self, env):
        # Benchmark verdicts are not inferred from the skill's grasp heuristic.
        success = bool((env.bridge.over or {}).get("success"))
        return EpisodeResult(success, self.observe(env).step, "finished")


class PolicyPrimitives:
    """Optional pi0_pick implementation, sharing service reset/budgets/stop rules."""

    def __init__(self, toolkit, config, *, services=None):
        self.toolkit, self.settings = toolkit, dict(config.policy)
        self.owned = services is None
        self.services = services or ServiceRuntime(
            *parse_services(config.services, config.bindings), builtin_registry()
        )
        self.binding = bind_policy(
            self.services, {"observation_format": "robodojo", **self.settings}, "vla"
        )
        self.robot = RobotCapabilities(
            toolkit._primitives.env, BridgeCodec(), policies={"vla": self.binding}
        )
        if self.owned:
            # Start local services before the cell runner enters its workspace.
            try:
                self.binding.reset()
            except BaseException:
                self.services.close()
                raise
        self.registry = CapabilityRegistry()
        register_policy_skill(
            self.registry,
            self.robot,
            {
                "name": "pi0_pick",
                "policy": "vla",
                "max_chunks": self.settings.get("max_chunks", 8),
                "max_steps": self.settings.get("max_steps", 400),
                "check_every": "action",
                "stop": {
                    "arms": {
                        arm: {"pose": f"{arm}_ee_pose", "gripper": f"{arm}_ee_joint_state"}
                        for arm in ("left", "right")
                    },
                    "descent": 0.06,
                    "lift": 0.04,
                    "closed": 0.55,
                },
            },
            instruction_source="model_code",
        )

    def pick(self, prompt=None, arm="right", max_chunks=8):
        if arm not in ("left", "right"):
            raise ValueError("Unknown monitored arm")
        arguments = {"max_chunks": max_chunks}
        if prompt is not None:
            arguments["prompt"] = prompt
        call = ToolCall(uuid4().hex, "pi0_pick", arguments)
        _, handler = self.registry.resolve(call)
        context = ToolExecutionContext(
            call.id,
            self.robot.observe(),
            self.toolkit._primitives.cancelled.is_set,
            lambda entry: None,  # main-thread codec records actual robot transitions
        )
        outcome = handler(call.arguments, context)
        data = dict(outcome.data)
        arms = {}
        for name, state in data.get("arms", {}).items():
            arms[name] = {
                "start_eef_z": state["start_z"],
                "min_eef_z": state["min_z"],
                "peak_eef_z": state["peak"],
                "peak_lift_m": state["peak"] - state["min_z"],
                "start_gripper": state["start_grip"],
                "final_gripper": state["last_grip"],
            }
        return {
            **data,
            "arms": arms,
            "monitored_arm": arm,
            "executed_steps": outcome.executed_steps,
            "budget_exhausted": data.get("stop_reason") in {"chunk_budget", "step_budget"},
        }

    def close(self):
        if self.owned:
            self.services.close()
