"""Host HexaShell's command stream on the benchmark owner's main thread."""

import json
import signal
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from robouse_rsi.config.hexashell import HexaShellConfig
from robouse_rsi.config.joint_motion import JointMotionSettings
from robouse_rsi.config.shell_profiles import (
    activate,
    digest,
    profile,
    task_prompt,
    verify_source,
)
from robouse_rsi.execution.actions.robodojo import RoboDojoExecution
from robouse_rsi.integrations.providers.codex_shell import (
    CodexShellSession,
    check_installation,
    prepare_workspace,
)
from robouse_rsi.orchestration.registry import builtin_workflows
from robouse_rsi.runtime.artifacts import ArtifactStore


class HexaShellContext:
    def __init__(self, environment, config, output, workspace, task, *, session_factory=None):
        from robouse_rsi.execution.tools.shell_registry import Registry
        from robouse_rsi.integrations.benchmarks.control.shell_episode import EpisodeAPI

        self.config = config
        self.output, self.workspace = Path(output), Path(workspace)
        self.tools = Registry(config.source_root, task)
        self.api = EpisodeAPI(
            environment, output, motion_settings=JointMotionSettings(**config.motion)
        )
        self.execution = RoboDojoExecution(environment)
        self.session = (session_factory or CodexShellSession)(config, workspace, output)
        self.processed = set()
        self.counter = 0
        self.pending = None
        self.finished = False
        self.task = task
        self.deadline = time.monotonic() + config.max_wall_seconds
        self.api.deadline = self.deadline

    def publish(self):
        self.api.save_observation(self.output / "obs")
        self.api.save_observation(self.workspace / "obs")
        from robouse_rsi.core.recording import record_evidence

        record_evidence(
            "benchmark",
            "observation.presented",
            step=self.api.step,
            state=self.api.state(),
            images={p.stem: str(p) for p in sorted((self.output / "obs").glob("*.png"))},
        )

    def prepare(self):
        self.execution.prepare()
        prepare_workspace(self.workspace, self.config.source_root)
        for directory in (self.output, self.workspace):
            (directory / "INTERFACE.md").write_text(self.tools.manual)
        self.publish()
        self.api.save_observation(self.output / "observations/000_initial")
        raw = self.execution.native_observation()
        self.prompt = task_prompt(
            self.config.source_root,
            self.task,
            raw.get("instruction", ""),
            use_reference_notes=self.config.use_reference_notes,
        )
        (self.output / "prompt.txt").write_text(self.prompt)
        ArtifactStore(self.output).write(
            "method.json",
            {
                "method": self.config.method,
                "task": self.task,
                "source": self.tools.source,
                "config": self.config.to_dict(),
                "manual_sha256": digest(self.tools.manual),
                "prompt_sha256": digest(self.prompt),
                "commands": sorted(self.tools.descriptors),
                "command_budget": 60,
                "step_limit": self.execution.limit,
                "harness": "RoboUse-RSI reconstruction of the public EpisodeAPI",
            },
        )

        from robouse_rsi.core.recording import record_evidence

        record_evidence(
            "runtime",
            "method.profile",
            **json.loads((self.output / "method.json").read_text()),
            manual=self.tools.manual,
            prompt=self.prompt,
        )

    def start(self):
        self.prepare()
        self.session.start(self.prompt)

    def ended(self):
        return self.api.over

    def next_command(self):
        if self.pending is not None:
            raise RuntimeError("Previous command has not been executed")
        while not self.ended():
            if time.monotonic() >= self.deadline:
                raise TimeoutError("HexaShell wall-time limit; episode is unscored")
            requests = sorted((self.workspace / "inbox").glob("*.json"))
            for path in requests:
                if path.name not in self.processed:
                    if path.is_symlink():
                        raise ValueError("Command requests cannot be symlinks")
                    self.pending = path
                    return path
            if self.session.poll() is not None:
                if not self.session.completed():
                    raise RuntimeError(
                        "Coding agent failed; see agent-events.jsonl and agent-stderr.log"
                    )
                self.api.stop("agent_exit")
                return None
            time.sleep(0.05)
        return None

    def execute(self, path):
        if path != self.pending or path.name in self.processed:
            raise ValueError("Only the current unexecuted command can be dispatched")
        request = json.loads(path.read_text())
        if not isinstance(request, dict) or set(request) != {"argv"}:
            raise ValueError("Expected a robo argv request")
        before, started = self.api.step, time.monotonic()
        from robouse_rsi.core.recording import current_sink

        sink = current_sink()

        def invoke():
            return self.tools.execute(self.api, request["argv"])

        result, code = (
            sink.call("runtime", "shell.command", invoke, request, role="executor")
            if sink
            else invoke()
        )
        self.counter += 1
        self.publish()
        snapshot = self.output / f"observations/{self.counter:04d}_step{self.api.step:05d}"
        self.api.save_observation(snapshot)
        receipt = {
            "result": result,
            "exit_code": code,
            "step_before": before,
            "step_after": self.api.step,
            "wall_seconds": time.monotonic() - started,
        }
        with (self.output / "commands.jsonl").open("a") as stream:
            stream.write(
                json.dumps({"request": request, **receipt, "observation": str(snapshot)}) + "\n"
            )
        from robouse_rsi.integrations.benchmarks.control.shell_episode import write_json

        write_json(self.output / "progress.json", {"counter": self.counter, **receipt})
        write_json(self.workspace / "outbox" / path.name, receipt)
        self.processed.add(path.name)
        self.pending = None

    def finish(self):
        if not self.ended():
            raise RuntimeError("Cannot score a running episode")
        verify_source(self.config.source_root)
        self.publish()
        verdict = self.execution.scored_result()
        ArtifactStore(self.output).write("benchmark-result.json", asdict(verdict))
        self.finished = True
        return {
            "method": "hexashell",
            "completed": True,
            "scored": True,
            "success": verdict.success,
            "benchmark": asdict(verdict),
            "status": self.api.stop_reason or "native_environment",
            "commands": self.api.commands_used,
            "steps": self.api.step,
        }

    def close(self):
        try:
            # Do not re-enter a failing simulator while cleaning up a policy.
            self.session.close(grace=10 if self.finished else 0)
        finally:
            try:
                self.api.close()
            finally:
                self.tools.close()


def run(environment, config_path, output, *, task, capture_only=False):
    config = HexaShellConfig.load(config_path)
    workflow = builtin_workflows().build(config.method, context_kind="shell")
    activate(config.source_root)
    profile(config.source_root, task)
    if not capture_only:
        check_installation(config)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    context = None
    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}

    def interrupted(*_):
        raise KeyboardInterrupt

    for sig in previous:
        signal.signal(sig, interrupted)
    result = {"method": "hexashell", "completed": False, "scored": False, "success": None}
    try:
        with tempfile.TemporaryDirectory(prefix="robouse-rsi-hexashell-") as workspace:
            try:
                context = HexaShellContext(environment, config, output, workspace, task)
                if capture_only:
                    context.prepare()
                    result.update(completed=True, status="capture_only", steps=context.api.step)
                else:
                    result = workflow.run(context)
            finally:
                if context is not None:
                    context.close()
    except BaseException as exc:
        result.update(
            completed=False,
            scored=False,
            success=None,
            status="interrupted" if isinstance(exc, KeyboardInterrupt) else "error",
        )
        result["error"] = {"type": type(exc).__name__, "detail": str(exc)}
        if context is not None:
            result.update(steps=context.api.step, commands=context.api.commands_used)
        raise
    finally:
        result["wall_seconds"] = time.monotonic() - started
        ArtifactStore(output).write("result.json", result)
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return result


def run_native(environment, config_path, output, *, task, capture_only=False):
    from robouse_rsi.runtime.hosts.native_episode import run_reported_episode

    return run_reported_episode(
        environment,
        config_path,
        output,
        task=task,
        capture_only=capture_only,
        runner=run,
        method="HexaShell",
    )
