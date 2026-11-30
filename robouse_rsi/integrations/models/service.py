"""Transport and local process adapters for the owned policy lifecycle."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from robouse_rsi.core.services import BaseAdapter, ServiceSpec
from robouse_rsi.integrations.configuration import endpoint, settings
from robouse_rsi.integrations.transport.policy import PolicyClient
from robouse_rsi.utils.paths import PROJECT_ROOT
from robouse_rsi.utils.process import stop_process


class PolicyAdapter(BaseAdapter):
    operations = frozenset(
        {
            "reset",
            "update_obs",
            "get_action",
            "predict_actions",
            "update_obs_batch",
            "get_action_batch",
            "finalize",
            "notify_action_rejection",
        }
    )
    exclusive = True

    def __init__(self, spec):
        self.config = settings(spec, {"endpoint", "timeout"}, {"endpoint"})
        self.endpoint = endpoint(self.config["endpoint"])
        self.client = None

    def start(self):
        self.client = PolicyClient(self.endpoint, timeout=float(self.config.get("timeout", 900)))

    def ready(self):
        return bool(self.client.health()["ready"])

    def call(self, operation, payload, options, context):
        if options:
            raise ValueError("Policy inference options belong in model settings or observation")
        if operation not in self.operations:
            raise ValueError(f"Unsupported policy operation: {operation}")
        if operation == "predict_actions":
            return self.client.predict_actions(payload)
        return self.client.call(operation, obs=payload)

    def close(self):
        if self.client is not None:
            self.client.close()
            self.client = None


class LocalPolicyAdapter(PolicyAdapter):
    def __init__(self, spec):
        self.launch = settings(
            spec,
            {
                "model",
                "benchmark",
                "model_settings",
                "python",
                "port",
                "log",
                "startup_timeout",
                "timeout",
            },
            {"model", "port"},
        )
        from robouse_rsi.config.policies import definition

        entry = definition(self.launch["model"])
        if self.launch.get("benchmark") and self.launch["benchmark"] not in entry.benchmarks:
            raise ValueError("Model and benchmark are incompatible")
        port = self.launch["port"]
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Policy port must be between 1 and 65535")
        self.process = self.log = self._config_path = None
        super().__init__(
            ServiceSpec(
                "policy_rpc",
                {
                    "endpoint": f"http://127.0.0.1:{port}",
                    "timeout": self.launch.get("timeout", 900),
                },
            )
        )

    def start(self):
        root = PROJECT_ROOT
        python = (
            Path(self.launch.get("python") or root / ".venv/bin/python").expanduser().absolute()
        )
        if not python.is_file():
            raise FileNotFoundError(python)
        from robouse_rsi.integrations.models.preflight import preflight_model

        preflight_model(self.launch["model"], self.launch.get("model_settings", {}))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", self.launch["port"]))
        log_path = (
            Path(self.launch.get("log") or root / "runs/services/policy.log")
            .expanduser()
            .absolute()
        )
        log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".json", prefix="robouse-rsi-policy-", delete=False
            ) as config:
                self._config_path = Path(config.name)
                json.dump(
                    {
                        "model": self.launch["model"],
                        "benchmark": self.launch.get("benchmark"),
                        "settings": self.launch.get("model_settings", {}),
                        "port": self.launch["port"],
                        "host": "127.0.0.1",
                    },
                    config,
                )
            self.log = log_path.open("a")
            self.process = subprocess.Popen(
                [
                    str(python),
                    "-m",
                    "robouse_rsi.cli.main",
                    "serve",
                    "policy",
                    "--config",
                    str(self._config_path),
                ],
                cwd=root,
                env={**os.environ, "PYTHONPATH": str(root)},
                stdout=self.log,
                stderr=subprocess.STDOUT,
            )
            super().start()
            deadline = time.monotonic() + float(self.launch.get("startup_timeout", 300))
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f"Policy exited during startup; inspect {log_path}")
                try:
                    if self.ready():
                        return
                except (OSError, RuntimeError):
                    pass
                time.sleep(0.2)
            raise TimeoutError(f"Policy startup timed out; inspect {log_path}")
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            super().close()
        finally:
            stop_process(self.process)
            if self.log is not None:
                self.log.close()
            if self._config_path is not None:
                self._config_path.unlink(missing_ok=True)
