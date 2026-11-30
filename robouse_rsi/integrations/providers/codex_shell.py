"""One native Codex CLI process per robot episode, with its own tool loop."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from robouse_rsi.integrations.providers.shell_accounting import event_accounting, read_events

# The model can inspect this transport client; frozen perception/motion tool
# implementations and all simulator state remain outside its readable roots.
CLIENT = """#!/usr/bin/python3
import fcntl,json,os,sys,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
with (root/".robo.lock").open("w") as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    state=json.loads((root/"obs/state.json").read_text())
    if state.get("episode_over"):
        print(json.dumps({"episode_over":True,"step":state["step"]}))
        sys.exit(3)
    name=f"{time.time_ns():020d}-{os.getpid()}.json"
    target=root/"inbox"/name
    temporary=target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"argv":["robo",*sys.argv[1:]]}))
    temporary.replace(target)
    response=root/"outbox"/name
    start=time.monotonic()
    while not response.exists():
        if time.monotonic()-start>600:
            print(json.dumps({"error":"client_timeout","use":"robo status"}))
            sys.exit(4)
        time.sleep(.05)
    receipt=json.loads(response.read_text())
    print(json.dumps(receipt["result"]))
    sys.exit(receipt["exit_code"])
"""


def prepare_workspace(workspace, hexa):
    workspace = Path(workspace)
    for directory in ("bin", "obs", "inbox", "outbox"):
        (workspace / directory).mkdir(parents=True, exist_ok=True)
    client = workspace / "bin/robo"
    client.write_text(CLIENT)
    client.chmod(0o755)
    python = workspace / "bin/python"
    if not python.exists():
        python.symlink_to("/usr/bin/python3")
    if hexa is not None and (Path(hexa) / "interface/frame.png").is_file():
        (workspace / "frame.png").write_bytes((Path(hexa) / "interface/frame.png").read_bytes())


def native_command(
    workspace,
    model="gpt-6-astra",
    effort="xhigh",
    output=None,
    python_packages=None,
    codex_bin=None,
):
    workspace = Path(workspace).resolve()
    binary = str(codex_bin or shutil.which("codex") or "codex")
    binary_dir = str(Path(binary).resolve().parent)
    permissions = {":minimal": "read", binary_dir: "read", str(workspace): "write"}
    shell_environment = {"PATH": str(workspace / "bin") + ":/usr/local/bin:/usr/bin:/bin"}
    if python_packages:
        permissions["/opt/hexashell-python"] = "read"
        shell_environment["PYTHONPATH"] = "/opt/hexashell-python"
    permissions_toml = (
        "{" + ", ".join(json.dumps(k) + "=" + json.dumps(v) for k, v in permissions.items()) + "}"
    )
    environment_toml = (
        "{" + ", ".join(k + "=" + json.dumps(v) for k, v in shell_environment.items()) + "}"
    )
    command = [
        binary,
        "--no-daemon",
        "exec",
        "--ignore-user-config",
        "--ignore-rules",
        "--ephemeral",
        "--skip-git-repo-check",
        "--model",
        model,
        "--cd",
        str(workspace),
        "-c",
        "model_reasoning_effort=" + json.dumps(effort),
        "-c",
        'approval_policy="never"',
        "-c",
        'default_permissions="hexashell"',
        "-c",
        "permissions.hexashell.filesystem=" + permissions_toml,
        "-c",
        "permissions.hexashell.network.enabled=false",
        "-c",
        "project_doc_max_bytes=0",
        "-c",
        "skills.max_context_tokens=1",
        "-c",
        'web_search="disabled"',
        "-c",
        "features.respect_system_proxy=true",
        "-c",
        'shell_environment_policy.inherit="none"',
        "-c",
        "shell_environment_policy.set=" + environment_toml,
        "-c",
        "shell_environment_policy.experimental_use_profile=false",
    ]
    # Preserve native shell, image viewing, history and compaction. Disable
    # unrelated external capabilities and delegation; this process is the robot
    # policy itself, not a coding subagent working on the repository.
    for name in (
        "multi_agent",
        "apps",
        "plugins",
        "hooks",
        "browser_use",
        "computer_use",
        "image_generation",
        "memories",
        "goals",
    ):
        command += ["-c", f"features.{name}=false"]
    command += ["-c", "features.code_mode=true", "-c", "features.code_mode_host=true"]
    if output:
        command += ["--output-last-message", str(workspace / "agent-final.txt")]
    command += ["--json", "-"]
    return command


def isolated_command(command, workspace, python_packages=None):
    """Clean mount namespace around the unchanged CLI and its native sandbox.

    The host's Snap nsfs mounts have non-absolute roots (mnt:[...]), rejected by
    this CLI version's mountinfo parser. A minimal outer namespace omits those
    mounts; the inner Codex permission profile still restricts shell/image IO.
    Auth stays at its existing path and is NOT readable by model tool commands.
    No project, benchmark, simulation, scoring or historical session is mounted.
    """
    binary = Path(command[0]).resolve()
    command = [str(binary), *command[1:]]
    account_dir = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
    wrapper = [
        "/usr/bin/bwrap",
        "--die-with-parent",
        "--unshare-pid",
        "--ro-bind",
        "/usr",
        "/usr",
        "--ro-bind",
        "/lib",
        "/lib",
        "--ro-bind",
        "/lib64",
        "/lib64",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/sbin",
        "/sbin",
        "--ro-bind",
        "/etc",
        "/etc",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--dir",
        str(account_dir),
        "--ro-bind",
        str(binary.parent),
        str(binary.parent),
        "--bind",
        str(workspace),
        str(workspace),
    ]
    if (Path(workspace) / "bin").is_dir():
        wrapper += ["--ro-bind", str(Path(workspace) / "bin"), "/usr/local/bin"]
    if python_packages:
        wrapper += ["--ro-bind", str(Path(python_packages).resolve()), "/opt/hexashell-python"]
    # Bind only the files consumed by the CLI authentication/model-catalog
    # implementation. Never read, print, copy, or put credentials into logs.
    for name in ("auth.json", "models_cache.json"):
        path = account_dir / name
        if path.is_file():
            wrapper += ["--ro-bind", str(path), str(path)]
    resolver = Path("/etc/resolv.conf").resolve()
    if str(resolver).startswith("/run/"):
        wrapper += ["--ro-bind", str(resolver.parent), str(resolver.parent)]
    return [*wrapper, "--chdir", str(workspace), "--", *command]


def check_installation(config):
    binary = str(config.codex_bin or shutil.which("codex") or "")
    if not binary or not shutil.which(binary) or not shutil.which("bwrap"):
        raise FileNotFoundError("HexaShell run needs Codex CLI and bubblewrap")
    if config.agent_python_packages and not config.agent_python_packages.is_dir():
        raise FileNotFoundError(config.agent_python_packages)
    help_text = subprocess.check_output([binary, "exec", "--help"], text=True, timeout=15)
    for flag in ("--ignore-user-config", "--ignore-rules", "--ephemeral", "--json"):
        if flag not in help_text:
            raise ValueError(f"Configured Codex CLI does not support {flag}")
    return subprocess.check_output([binary, "--version"], text=True, timeout=15).strip()


class CodexShellSession:
    """One isolated coding-agent process per episode; no robot state in this layer."""

    def __init__(self, config, workspace, output):
        self.config, self.workspace, self.output = config, Path(workspace), Path(output)
        self.process = None
        self.streams = []
        self.started = None
        from uuid import uuid4

        self.recording_id = uuid4().hex
        self._event_offset = 0

    def record(self, event, **data):
        from robouse_rsi.core.recording import current_sink

        sink = current_sink()
        if sink is not None:
            sink.event(
                "llm",
                event,
                operation_id=self.recording_id,
                role="planner",
                data={"session_id": self.recording_id, **data},
            )

    def start(self, prompt):
        config, workspace = self.config, self.workspace
        binary = Path(config.codex_bin or shutil.which("codex")).resolve()
        (workspace / "bin/codex-linux-sandbox").symlink_to(binary)
        command = isolated_command(
            native_command(
                workspace,
                config.model,
                config.reasoning_effort,
                output=self.output,
                python_packages=config.agent_python_packages,
                codex_bin=binary,
            ),
            workspace,
            config.agent_python_packages,
        )
        allowed = {
            "HOME",
            "USER",
            "LOGNAME",
            "LANG",
            "TZ",
            "CODEX_HOME",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
        }
        environment = {
            k: v
            for k, v in os.environ.items()
            if k in allowed
            or k.startswith("LC_")
            or k.lower() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}
        }
        environment["PATH"] = str(workspace / "bin") + ":/usr/local/bin:/usr/bin:/bin"
        self.streams = [
            (self.output / "agent-events.jsonl").open("w"),
            (self.output / "agent-stderr.log").open("w"),
        ]
        self.record(
            "shell.session.started",
            prompt=prompt,
            model=config.model,
            visibility="sdk_public_events_only",
            training_eligible=False,
        )
        self.started = time.monotonic()
        self.process = subprocess.Popen(
            command,
            cwd=workspace,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=self.streams[0],
            stderr=self.streams[1],
            text=True,
            start_new_session=True,
        )
        (self.output / "agent-process.json").write_text(json.dumps({"pid": self.process.pid}))
        self.process.stdin.write(prompt)
        self.process.stdin.close()

    def publish_progress(self):
        """Publish complete SDK lines while the process runs; retry partial lines."""
        path = self.output / "agent-events.jsonl"
        if not path.exists():
            return
        events = []
        with path.open("rb") as stream:
            stream.seek(self._event_offset)
            while line := stream.readline():
                if not line.endswith(b"\n"):
                    break
                self._event_offset = stream.tell()
                try:
                    value = json.loads(line)
                except (ValueError, UnicodeError):
                    continue  # Final accounting reports malformed lines.
                if isinstance(value, dict):
                    events.append(value)
        if events:
            self.record(
                "shell.session.progress",
                events=events,
                visibility="sdk_public_events_only",
                training_eligible=False,
            )

    def poll(self):
        self.publish_progress()
        return self.process.poll()

    def completed(self):
        events, malformed = read_events(self.output / "agent-events.jsonl")
        return (
            self.poll() == 0
            and not malformed
            and any(e.get("type") == "turn.completed" for e in events)
            and not any(e.get("type") in ("turn.failed", "error") for e in events)
        )

    def close(self, *, grace=0):
        if self.process is not None:
            try:
                self.process.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                pass
            # Kill the owned group even if the leader already exited.
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()
            finally:
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        for stream in self.streams:
            stream.close()
        for filename in ("agent-final.txt", "notes.md"):
            path = self.workspace / filename
            if path.is_file() and not path.is_symlink():
                (self.output / filename).write_bytes(path.read_bytes())
        self.publish_progress()
        events, malformed = read_events(self.output / "agent-events.jsonl")
        result = {
            "returncode": self.poll() if self.process is not None else None,
            "wall_seconds": time.monotonic() - self.started if self.started else None,
            "accounting": event_accounting(events, malformed),
        }
        (self.output / "agent-exit.json").write_text(json.dumps(result, indent=2))
        self.record(
            "shell.session.completed",
            **result,
            visibility="sdk_public_events_only",
            training_eligible=False,
        )
