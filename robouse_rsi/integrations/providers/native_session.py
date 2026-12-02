"""Own an isolated native planner process; execute no robot operations here."""

import json
import os
import queue
import subprocess
import threading
from pathlib import Path

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import settings


class NativeSessionAdapter(BaseAdapter):
    operations = frozenset({"next", "finish"})
    exclusive = True

    def __init__(self, spec):
        self.config = settings(
            spec,
            {
                "python",
                "model",
                "backend",
                "binary",
                "effort",
                "timeout",
                "max_turns",
                "context_window",
                "compact_token_limit",
            },
            {"python", "model"},
        )
        if self.config.get("backend", "codex") != "codex":
            raise ValueError("Native backend currently supports codex")
        self.process = None
        self.log = None

    def _start_process(self, payload, options, context):
        directory = Path(options["directory"]).resolve().parent / "native-session"
        directory.mkdir(parents=True, exist_ok=False)
        self.log = (directory / "stderr.log").open("w")
        env = os.environ.copy()
        env["PYTHONPATH"] = (
            str(Path(__file__).resolve().parents[3]) + os.pathsep + env.get("PYTHONPATH", "")
        )
        for key in ("OPENAI_API_KEY", "ASTRA_API_KEY", "CODEX_API_KEY"):
            env.pop(key, None)
        self.process = subprocess.Popen(
            [self.config["python"], "-u", "-m", "robouse_rsi.cli.main", "serve", "planner"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            text=True,
            bufsize=1,
            env=env,
        )
        self.events = queue.Queue()
        from robouse_rsi.core.recording import current_operation, current_sink

        sink, parent = current_sink(), current_operation()

        def read():
            try:
                for line in self.process.stdout:
                    value = json.loads(line)
                    if value.get("kind") == "telemetry":
                        if sink is not None:
                            sink.event(
                                "llm",
                                "sdk.event",
                                operation_id=parent,
                                role=context.role,
                                data={
                                    "session_id": context.session,
                                    "visibility": "sdk_public_events",
                                    **value,
                                },
                            )
                    else:
                        self.events.put(value)
            except Exception as exc:
                self.events.put({"kind": "error", "error": str(exc)})
            finally:
                self.events.put({"kind": "error", "error": "Native planner exited"})

        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()
        self._send(
            {
                "kind": "start",
                "config": dict(self.config),
                "directory": str(directory),
                **payload["start"],
            }
        )

    def _send(self, message):
        self.process.stdin.write(json.dumps(message, allow_nan=False) + "\n")
        self.process.stdin.flush()

    def call(self, operation, payload, options, context):
        payload = payload or {}
        if operation == "finish":
            if self.process is not None:
                try:
                    self._send({"kind": "stop", **payload})
                finally:
                    self.close()
            return {"closed": True}
        if operation != "next":
            raise ValueError(operation)
        if self.process is None:
            if "start" not in payload:
                raise ValueError("First native request must initialize the session")
            self._start_process(payload, options, context)
        elif "start" in payload:
            raise RuntimeError("Native session already started")
        for feedback in payload.get("feedback", []):
            self._send({"kind": "feedback", **feedback})
        try:
            return self.events.get(
                timeout=float(options.get("timeout", self.config.get("timeout", 1500)))
            )
        except queue.Empty as exc:
            self.close()
            raise TimeoutError("Native planner exceeded its response timeout") from exc

    def close(self):
        process = self.process
        if process is None:
            return
        try:
            if process.poll() is None:
                try:
                    self._send({"kind": "stop", "feedback": [], "status": "service_closed"})
                    process.wait(timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            process.stdin.close()
            self.reader.join(timeout=2)
            process.stdout.close()
        finally:
            self.process = None
            self.log.close()
