"""Shared main-thread benchmark control and independently killable code-policy processes."""

import hashlib
import json
import os
import socket
import time
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path

from openrsi.core.execution import POLICY_WAIT
from openrsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec
from openrsi.integrations.benchmarks.observations.python_cells import (
    joint_action,
    public_observation,
)
from openrsi.integrations.transport.native_policy import receive, send
from openrsi.orchestration.registry import builtin_methods
from openrsi.runtime.artifacts import ArtifactStore
from openrsi.runtime.launch.processes import owned_process
from openrsi.utils.paths import PROJECT_ROOT


class PolicyProcess:
    def __init__(self, config_path, config, output, *, capture_only=False):
        self.resources = ExitStack()
        self.parent, child = socket.socketpair()
        self.resources.callback(self.parent.close)
        try:
            log = self.resources.enter_context((output / "policy.log").open("w"))
            command = [
                str(config.policy_python),
                "-u",
                "-m",
                "openrsi.cli.main",
                getattr(config, "worker_command", "pyrualean-worker"),
                "--config",
                str(config_path),
                "--fd",
                str(child.fileno()),
                "--output",
                str(output / "upstream"),
            ]
            if capture_only:
                command.append("--capture-only")
            environment = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT), "PYTHONNOUSERSITE": "1"}
            environment.pop("PYTHONHOME", None)
            self.process = self.resources.enter_context(
                owned_process(
                    command,
                    cwd=PROJECT_ROOT,
                    env=environment,
                    pass_fds=(child.fileno(),),
                    stdout=log,
                    stderr=log,
                )
            )
            ArtifactStore(output).write(
                "policy-process.json", {"pid": self.process.pid, "command": command}
            )
        except BaseException:
            self.resources.close()
            raise
        finally:
            child.close()

    def call(self, operation, *, timeout, **values):
        if self.process.poll() is not None:
            raise RuntimeError(
                f"Code policy worker exited {self.process.returncode}; see policy.log"
            )
        self.parent.settimeout(max(0.01, timeout))
        send(self.parent, {"operation": operation, **values})
        response = receive(self.parent)
        if not response.get("ok"):
            raise RuntimeError("Invalid Code policy worker response")
        return response.get("result")

    def close(self):
        self.resources.close()


class NativeCodeContext:
    config_type = None
    method_name = "code_policy"

    def __init__(
        self,
        environment,
        config_path,
        output,
        task,
        *,
        capture_only=False,
        process_factory=PolicyProcess,
    ):
        self.env = environment
        self.config_path = Path(config_path).absolute()
        self.config = self.config_type.load(config_path)
        self.output, self.task = Path(output), task
        self.capture_only = capture_only
        self.process_factory = process_factory
        self.policy = None
        self.codec = RoboDojoCodec()
        self.store = ArtifactStore(self.output)
        self.deadline = time.monotonic() + self.config.max_wall_seconds
        self.policy_finished = False
        self.pending = None
        self.pending_operation = None
        self.actions = 0
        # The shared host enables RoboDojo's render_sync and waitIdle settings.
        # Match upstream's old-client fallback if that module is absent.
        try:
            from env.camera_manager.capture import render_sync  # noqa: F401

            self.pictures_behind = 0
        except ImportError:
            self.pictures_behind = 1

    @property
    def step(self):
        return int(self.env.take_action_cnt[0])

    def status(self):
        return {
            "step": self.step,
            "step_limit": int(self.env.step_lim),
            "task_name": self.task,
            "eval_seed": int(self.env.eval_seed),
            "layout": int(self.env.env_seeds[0]),
            "pictures_behind": self.pictures_behind,
        }

    def call(self, operation, **values):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Code policy wall-time limit; attempt is unscored")
        return self.policy.call(operation, timeout=min(remaining, 30), **values)

    def observation(self):
        return public_observation(self.env.get_obs(), self.status())

    def start(self):
        self.codec.prepare_evaluation(self.env)
        source = self.source_record()
        observation = self.observation()
        self.store.write("initial-observation.json", observation)
        self.store.write(
            "method.json",
            {
                "method": self.config.method,
                "source": source,
                "config": self.config.to_dict(),
                "robot": "arx_x5",
                "runtime": self.config.model_transport,
                "api": getattr(self.config, "api", "openai"),
                "arm": "cells",
                "primitives": getattr(self.config, "primitives", "no-vla"),
                "images": "on-demand",
                "feedback": "pure",
                "capture_only": self.capture_only,
                **self.status(),
            },
        )
        self.policy = self.process_factory(
            self.config_path, self.config, self.output, capture_only=self.capture_only
        )
        self.call("start", observation=observation)

    def ended(self):
        return self.policy_finished or (not self.capture_only and self.env.is_episode_end())

    def next_action(self):
        if self.pending is not None:
            raise RuntimeError("Previous action has not been executed")
        while not self.ended():
            actions = self.call("action")
            self.pending_operation = None
            if isinstance(actions, dict) and "actions" in actions:
                self.pending_operation = actions.get("parent_operation_id")
                if not isinstance(self.pending_operation, str) or not self.pending_operation:
                    raise ValueError("Action provenance requires a nonempty operation id")
                actions = actions["actions"]
            if actions == POLICY_WAIT:
                continue
            if actions == []:
                self.policy_finished = True
                return None
            if self.capture_only:
                raise ValueError("Capture-only policy cannot request an action")
            if not isinstance(actions, list) or len(actions) != 1:
                raise ValueError("Expected exactly one Code policy native action")
            self.pending = joint_action(actions[0])
            return self.pending
        return None

    def execute(self, action):
        if action is not self.pending or self.pending is None:
            raise ValueError("Only the current unexecuted action can be dispatched")
        if self.ended() or time.monotonic() >= self.deadline:
            raise RuntimeError("Cannot execute an action after episode termination")
        before, started = self.step, time.monotonic()
        error = None
        try:
            from openrsi.core.recording import current_sink, recording_scope
            from openrsi.core.types import Action, ActionChunk

            chunk = ActionChunk((Action("robot", "joint", action),), source="python_cells")
            sink = current_sink()
            with recording_scope(sink, self.pending_operation):

                def invoke():
                    return self.codec.execute(self.env, chunk)

                if sink:
                    sink.call("benchmark", "execute", invoke, chunk, role="environment")
                else:
                    invoke()
        except BaseException as exc:
            error = {"type": type(exc).__name__, "detail": str(exc)}
            raise
        finally:
            receipt = {
                "action": action,
                "step_before": before,
                "step_after": self.step,
                "wall_seconds": time.monotonic() - started,
                "error": error,
            }
            with (self.output / "actions.jsonl").open("a") as stream:
                stream.write(json.dumps(receipt) + "\n")
            self.store.write("progress.json", receipt)
            self.pending = None
        if self.step != before + 1:
            raise ValueError("One Code policy action must advance exactly one native step")
        self.actions += 1
        # Supply the final public state too, so the upstream step counter does
        # not omit the terminal action. No native success flag enters this observation.
        self.call("observe", observation=self.observation())

    def finish(self):
        if not self.ended():
            raise RuntimeError("Cannot finish an active policy")
        if self.capture_only:
            verdict = None
        else:
            if not self.env.is_episode_end():
                self.env.success[0] = False
                self.env.is_episode_end()
            verdict = asdict(self.codec.result(self.env))
            self.call("end", verdict={**self.status(), "success": verdict["success"]})
        deadline = min(self.deadline, time.monotonic() + self.config.wrap_up_seconds)
        policy_result = None
        while time.monotonic() < deadline:
            policy_result = self.call("result")
            if policy_result is not None:
                break
            time.sleep(0.05)
        if policy_result is None:
            raise TimeoutError(
                "Code policy did not finish its policy record before wrap-up deadline"
            )
        self.store.write("policy-result.json", policy_result)
        from openrsi.core.recording import record_evidence

        record_evidence("runtime", "code_policy.result", **policy_result)
        allowed = ("capture_only",) if self.capture_only else ("completed", "call_budget")
        if (
            policy_result.get("status") not in allowed
            or policy_result.get("error")
            or (policy_result.get("generation") or {}).get("errors")
            or policy_result.get("openai_returncode", 0) != 0
        ):
            raise RuntimeError(
                f"Code policy policy failed: {policy_result.get('status')}; see policy-result.json"
            )
        if verdict is not None and policy_result.get("environment_success") != verdict["success"]:
            raise ValueError("Policy record disagrees with the native reward predicate")
        self.source_record()
        prompt = self.output / "upstream/prompt.txt"
        result = {
            "method": self.method_name,
            "completed": True,
            "scored": not self.capture_only,
            "success": verdict["success"] if verdict else None,
            "benchmark": verdict,
            "steps": self.step,
            "actions": self.actions,
            "status": policy_result["status"],
            "policy_result": "upstream/result.json",
        }
        if prompt.is_file():
            result["prompt_sha256"] = hashlib.sha256(prompt.read_bytes()).hexdigest()
        return result

    def close(self):
        if self.policy is not None:
            self.policy.close()


def run(environment, config_path, output, *, task, capture_only=False, context_type):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    context = None
    result = {
        "method": context_type.method_name,
        "completed": False,
        "scored": False,
        "success": None,
    }
    started = time.monotonic()
    try:
        context = context_type(environment, config_path, output, task, capture_only=capture_only)
        workflow = builtin_methods().build(context.config.method, context_kind="native_policy")
        result = workflow.run(context)
    except BaseException as exc:
        result.update(status="error", error={"type": type(exc).__name__, "detail": str(exc)})
        if context is not None:
            result.update(steps=context.step, actions=context.actions)
        raise
    finally:
        try:
            if context is not None:
                context.close()
        finally:
            result["wall_seconds"] = time.monotonic() - started
            ArtifactStore(output).write("result.json", result)
    return result
