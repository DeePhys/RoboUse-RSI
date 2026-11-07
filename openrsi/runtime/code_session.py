"""Persistent code and frozen knowledge using OpenRSI's shared cell kernel.

The source branch's unlicensed EmbodiedEvo worker/snippet copies are not used.
Robot primitives still run on the owning thread through RobotCapabilities.
"""

import hashlib
import json
import math
import time
from dataclasses import asdict, replace
from pathlib import Path

from openrsi.components.actions.chunks import native_chunk
from openrsi.components.memory.workspace import WorkspaceKnowledge
from openrsi.core.decisions import Capability, ToolOutcome
from openrsi.runtime.cell_kernel.host import Kernel, Stop
from openrsi.utils.io.json import atomic_json
from openrsi.utils.serialization import plain


class PersistentCodeSession:
    def __init__(
        self,
        robot,
        directory,
        *,
        knowledge_access,
        allow_reset=False,
        knowledge_root,
        frozen_root,
        timeout=10,
        max_executions=10,
        max_steps=20,
        publication="agent",
        wall_timeout=600,
        reset_scene=None,
        clock=time.monotonic,
        context_file=None,
        context_sha256=None,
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
        if publication not in ("agent", "external"):
            raise ValueError("Invalid publication owner")
        self.publication = publication
        if type(allow_reset) is not bool:
            raise ValueError("allow_reset must be boolean")
        self.allow_reset, self.timeout = allow_reset, timeout
        self.maximum, self.max_steps = max_executions, max_steps
        if (
            type(wall_timeout) not in (int, float)
            or not math.isfinite(wall_timeout)
            or not 0 < wall_timeout <= 86400
        ):
            raise ValueError("wall_timeout must be in (0, 86400]")
        self.clock, self.started = clock, clock()
        self.wall_timeout, self.reset_scene = wall_timeout, reset_scene
        self.count = self.steps = self.total_steps = self.resets = 0
        self.last_observation = None
        self.knowledge = WorkspaceKnowledge(
            knowledge_root, access=knowledge_access, frozen_root=frozen_root
        )
        self.history_context = None
        if context_file is not None:
            if knowledge_access != "read" or allow_reset:
                raise ValueError("History context is Test-only")
            data = Path(context_file).read_bytes()
            if hashlib.sha256(data).hexdigest() != context_sha256:
                raise ValueError("Public history checksum mismatch")
            self.history_context = json.loads(data)
            if self.history_context.get("protocol") != "embodied-evo-public-history-v1":
                raise ValueError("Invalid public history protocol")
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

    def budget(self):
        elapsed = max(0, self.clock() - self.started)
        remaining = max(0, self.max_steps - self.steps)
        observation = self.last_observation
        if observation is not None and observation.episode_step_limit is not None:
            remaining = min(remaining, max(0, observation.episode_step_limit - observation.step))
        return {
            "executions_used": self.count,
            "executions_remaining": max(0, self.maximum - self.count),
            "native_steps_used": self.steps,
            "native_steps_remaining": remaining,
            "total_executed_steps": self.total_steps,
            "resets": self.resets,
            "elapsed_seconds": elapsed,
            "seconds_remaining": max(0, self.wall_timeout - elapsed),
            "reset_available": self.allow_reset and self.reset_scene is not None,
        }

    def publish_budget(self):
        atomic_json(
            self.directory / "session-state.json",
            {
                "budget": self.budget(),
                "updated_at": time.time(),
                "closed": self.closed,
            },
        )

    def _dispatch(self, operation, args, kwargs):
        context = self._context
        if context is None or context.cancelled():
            raise Stop("code execution cancelled")
        if self.budget()["seconds_remaining"] <= 0:
            raise Stop("exploration wall budget exhausted")
        if kwargs or (operation != "step" and args):
            raise ValueError(
                f"{operation} accepts {'one action' if operation == 'step' else 'no arguments'}"
            )
        if operation == "get_instruction":
            return self.robot.observe().instruction
        if operation == "get_observation":
            return asdict(self.robot.observe())
        if operation == "reset":
            if not self.allow_reset:
                raise PermissionError("reset forbidden in this session")
            if self.reset_scene is None:
                raise NotImplementedError("Same-scene reset not configured")
            self.reset_scene()
            self.steps = 0
            self.resets += 1
            self.last_observation = self.robot.observe()
            return asdict(self.last_observation)
        if operation != "step":
            raise ValueError("Unknown primitive")
        if len(args) != 1:
            raise ValueError("step expects one action")
        if self.robot.done():
            raise Stop("environment_terminal")
        if self.steps >= self.max_steps:
            raise ValueError("step expects one action within control budget")
        before = self.robot.observe().step
        try:
            outcome = self.robot._execute(native_chunk([args[0]], "python_cell"), context)
        finally:
            delta = self.robot.observe().step - before
            self.steps += delta
            self.total_steps += delta
        if outcome.status in ("completed", "interrupted") and self.robot.done():
            raise Stop("environment_terminal")
        if outcome.status != "completed":
            raise RuntimeError(f"Native step {outcome.status}")
        return asdict(self.robot.observe())

    def execute(self, arguments, context):
        if self.closed:
            raise RuntimeError("Code session is closed")
        if self.count >= self.maximum:
            raise RuntimeError("Code execution budget exhausted")
        if self.budget()["seconds_remaining"] <= 0:
            self.close()
            raise RuntimeError("Exploration wall budget exhausted")
        code = arguments["code"]
        if not isinstance(code, str) or not 0 < len(code) <= 50000:
            raise ValueError("code must contain 1..50000 characters")
        self.count += 1
        self.directory.mkdir(parents=True, exist_ok=True)
        stem = self.directory / f"code-{self.count:04d}"
        stem.with_suffix(".py").write_text(code, encoding="utf-8")
        # A submission replaces the editable program while prior versions remain
        # immutable. Execution still shares this episode's Python namespace.
        solution = self.directory / "workspace" / "solution.py"
        solution.parent.mkdir(parents=True, exist_ok=True)
        solution.write_text(code, encoding="utf-8")
        self.kernel.total_s = min(self.timeout, self.budget()["seconds_remaining"])
        self.kernel.idle_s = self.kernel.total_s
        before = self.robot.observe()
        self._context = context
        # Restore the public primitive bindings each cell; other user definitions persist.
        bindings = "get_instruction = robot.get_instruction; get_observation = robot.get_observation; step = robot.step; reset = robot.reset\n"
        try:
            result = self.kernel.run(bindings + code, cancelled=context.cancelled)
            terminal = (
                result.stopped
                and not result.restarted
                and result.error in (None, "EpisodeOver: environment_terminal")
                and any(call.get("stop") == "environment_terminal" for call in result.calls)
                and self.robot.done()
            )
            data = {
                "ok": terminal or result.error is None,
                "stdout": result.output,
                "stderr": "" if terminal else result.error or "",
                "calls": result.calls,
            }
            if terminal:
                data["reason"] = "environment_terminal"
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
        self.last_observation = after
        data["observation"] = {"step": after.step, "robot_state": after.robot_state}
        data["budget"] = self.budget()
        data["solution"] = {"path": "workspace/solution.py", "version": stem.name + ".py"}
        self.publish_budget()
        atomic_json(stem.with_suffix(".json"), plain(data))
        status = "completed" if data["ok"] else "error"
        if data.get("reason") == "environment_terminal":
            status = "interrupted"
        return ToolOutcome(status, after.step - before.step, data)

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
            Capability("knowledge.read", "Read the current Skills and Lessons.", schema({}, [])),
            lambda a, c: ToolOutcome("completed", data={"files": self.knowledge.files()}),
        )
        if self.knowledge.access == "write":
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
        if self.knowledge.access == "write" and self.publication == "agent":
            tools.register(
                Capability(
                    "knowledge.freeze",
                    "Publish an immutable Skills/Lessons snapshot.",
                    schema({}, []),
                ),
                lambda a, c: ToolOutcome("completed", data=self.knowledge.freeze()),
            )

    def _write(self, arguments):
        revision = self.knowledge.write(arguments["path"], arguments["content"])
        return ToolOutcome("completed", data={"written": arguments["path"], **revision})

    def close(self):
        self.closed = True
        self.kernel.close()
        self.publish_budget()


class SessionAgent:
    """Close owned code resources on every AgentRunner exit, including failures."""

    def __init__(self, agent, session):
        self.agent, self.session = agent, session

    def decide(self, request, **options):
        from openrsi.core.decisions import Decision

        self.session.last_observation = request.observation
        budget = self.session.budget()
        self.session.publish_budget()
        if budget["seconds_remaining"] <= 0:
            return Decision("finish", result={"message": "Exploration wall budget exhausted"})
        knowledge = {}
        if self.session.knowledge.access == "read":
            files = self.session.knowledge.files()
            knowledge = {
                "frozen_knowledge": {
                    "sha256": self.session.knowledge.digest(files),
                    "files": files,
                }
            }
        return self.agent.decide(
            replace(
                request,
                trigger={
                    **request.trigger,
                    "code_session_budget": budget,
                    **knowledge,
                    **(
                        {"provided_exploration_history": self.session.history_context}
                        if self.session.history_context is not None
                        else {}
                    ),
                },
            ),
            **options,
        )

    def finish_session(self, feedback, *, status):
        try:
            finish = getattr(self.agent, "finish_session", None)
            if finish:
                finish(feedback, status=status)
        finally:
            self.session.close()
