"""Persistent code and frozen knowledge using OpenRSI's shared cell kernel.

The source branch's unlicensed EmbodiedEvo worker/snippet copies are not used.
Robot primitives still run on the owning thread through RobotCapabilities.
"""

import math
from dataclasses import asdict
from pathlib import Path

from openrsi.components.actions.chunks import native_chunk
from openrsi.components.memory.embodied_evo import EvoKnowledge
from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.runtime.cell_kernel.host import Kernel, Stop
from openrsi.runtime.recording import atomic_json
from openrsi.utils.serialization import plain


class EvoSession:
    def __init__(
        self,
        robot,
        directory,
        *,
        phase,
        knowledge_root,
        frozen_root,
        timeout=10,
        max_executions=10,
        max_steps=20,
    ):
        if (
            type(timeout) not in (int, float)
            or not math.isfinite(timeout)
            or not 0 < timeout <= 300
        ):
            raise ValueError("timeout must be in (0, 300]")
        if any(type(v) is not int or v < 1 for v in (max_executions, max_steps)):
            raise ValueError("execution and step budgets must be positive")
        self.robot, self.directory = robot, Path(directory)
        self.phase, self.timeout = phase, timeout
        self.maximum, self.max_steps = max_executions, max_steps
        self.count = self.steps = 0
        self.knowledge = EvoKnowledge(knowledge_root, phase=phase, frozen_root=frozen_root)
        workspace = self.directory / "workspace"
        for root in (self.knowledge.root, self.knowledge.frozen_root):
            if root.resolve().is_relative_to(
                workspace.resolve()
            ) or workspace.resolve().is_relative_to(root.resolve()):
                raise ValueError("Code workspace and transferable knowledge must be separate")
        self.kernel = Kernel(
            workspace,
            self._dispatch,
            cpu_s=timeout,
            idle_s=timeout,
            total_s=timeout,
            proxy="openrsi.components.tools.code_primitives",
        )
        self.closed = False
        self._context = None

    def _dispatch(self, operation, args, kwargs):
        context = self._context
        if context is None or context.cancelled():
            raise Stop("code execution cancelled")
        if kwargs or (operation != "step" and args):
            raise ValueError(
                f"{operation} accepts {'one action' if operation == 'step' else 'no arguments'}"
            )
        if operation == "get_instruction":
            return self.robot.observe().instruction
        if operation == "get_observation":
            return asdict(self.robot.observe())
        if operation == "reset":
            if self.phase == "test":
                raise PermissionError("reset forbidden in Test")
            raise NotImplementedError("Same-scene reset not configured")
        if operation != "step":
            raise ValueError("Unknown primitive")
        if len(args) != 1 or self.steps >= self.max_steps:
            raise ValueError("step expects one action within control budget")
        before = self.robot.observe().step
        try:
            outcome = self.robot._execute(native_chunk([args[0]], "embodied_evo"), context)
        finally:
            self.steps += self.robot.observe().step - before
        if outcome.status != "completed":
            raise RuntimeError(f"Native step {outcome.status}")
        return asdict(self.robot.observe())

    def execute(self, arguments, context):
        if self.closed:
            raise RuntimeError("Code session is closed")
        if self.count >= self.maximum:
            raise RuntimeError("Code execution budget exhausted")
        code = arguments["code"]
        if not isinstance(code, str) or not 0 < len(code) <= 50000:
            raise ValueError("code must contain 1..50000 characters")
        self.count += 1
        self.directory.mkdir(parents=True, exist_ok=True)
        stem = self.directory / f"code-{self.count:04d}"
        stem.with_suffix(".py").write_text(code, encoding="utf-8")
        before = self.robot.observe()
        self._context = context
        # Restore the public primitive bindings each cell; other user definitions persist.
        bindings = "get_instruction = robot.get_instruction; get_observation = robot.get_observation; step = robot.step; reset = robot.reset\n"
        try:
            result = self.kernel.run(bindings + code, cancelled=context.cancelled)
            data = {
                "ok": result.error is None,
                "stdout": result.output,
                "stderr": result.error or "",
                "calls": result.calls,
            }
            if (
                result.stopped
                or result.restarted
                or (
                    result.error
                    and result.error.startswith(("CellTimeout:", "Interrupted:", "Cancelled:"))
                )
            ):
                self.close()
        except Exception as exc:
            self.close()
            data = {"ok": False, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}
        finally:
            self._context = None
        after = self.robot.observe()
        data["observation"] = {"step": after.step, "robot_state": after.robot_state}
        atomic_json(stem.with_suffix(".json"), plain(data))
        return ToolOutcome("completed" if data["ok"] else "error", after.step - before.step, data)

    def register(self, tools):
        def schema(properties, required):
            return {
                "type": "object",
                "additionalProperties": False,
                "properties": properties,
                "required": required,
            }

        tools.register(
            Capability(
                "python.execute",
                "Execute Python in this persistent session.",
                schema({"code": {"type": "string", "maxLength": 50000}}, ["code"]),
                "motion",
            ),
            self.execute,
        )
        tools.register(
            Capability("knowledge.read", "Read frozen Skills and Lessons.", schema({}, [])),
            lambda a, c: ToolOutcome("completed", data={"files": self.knowledge.files()}),
        )
        if self.phase == "playground":
            tools.register(
                Capability(
                    "knowledge.write",
                    "Save a Skill or Lesson.",
                    schema(
                        {"path": {"type": "string"}, "content": {"type": "string"}},
                        ["path", "content"],
                    ),
                ),
                lambda a, c: self._write(a),
            )
            tools.register(
                Capability(
                    "knowledge.freeze", "Freeze only Skills/Lessons before Test.", schema({}, [])
                ),
                lambda a, c: ToolOutcome("completed", data=self.knowledge.freeze()),
            )

    def _write(self, arguments):
        self.knowledge.write(arguments["path"], arguments["content"])
        return ToolOutcome("completed", data={"written": arguments["path"]})

    def close(self):
        self.closed = True
        self.kernel.close()


class EvoAgent:
    """Close owned code resources on every AgentRunner exit, including failures."""

    def __init__(self, agent, session):
        self.agent, self.session = agent, session

    def decide(self, request, **options):
        return self.agent.decide(request, **options)

    def finish_session(self, feedback, *, status):
        try:
            finish = getattr(self.agent, "finish_session", None)
            if finish:
                finish(feedback, status=status)
        finally:
            self.session.close()
