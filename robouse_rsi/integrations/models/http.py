import os

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import endpoint, settings
from robouse_rsi.utils.paths import PROJECT_ROOT


class PolicyHTTPAdapter(BaseAdapter):
    """Compatibility with existing Cosmos binary inference endpoints."""

    operations = frozenset({"predict_actions"})

    def __init__(self, spec):
        self.config = settings(spec, {"endpoint", "timeout", "retries"}, {"endpoint"})
        self.endpoint = endpoint(self.config["endpoint"])
        self.client = None

    def start(self):
        from robouse_rsi.integrations.transport.inference.client import CosmosPolicyClient

        self.client = CosmosPolicyClient(
            self.endpoint,
            timeout_seconds=float(self.config.get("timeout", 900)),
            retries=int(self.config.get("retries", 1)),
        )

    def ready(self):
        from robouse_rsi.integrations.transport.inference.client import CosmosPolicyClient

        return bool(CosmosPolicyClient(self.endpoint, timeout_seconds=2, retries=0).health())

    def call(self, operation, payload, options, context):
        if options:
            raise ValueError("Inference options belong in InferenceRequest")
        return self.client.infer_request(payload)

    def close(self):
        self.client = None


class LocalPi05Adapter(PolicyHTTPAdapter):
    """Legacy binary endpoint around the registered RoboUse-RSI pi05 model."""

    def __init__(self, spec):
        from pathlib import Path

        from robouse_rsi.core.services import ServiceSpec

        config = settings(
            spec,
            {"python", "weights", "device", "port", "timeout", "startup_timeout", "log"},
            {"weights", "port", "log"},
        )
        self.python = Path(config.get("python", PROJECT_ROOT / ".venv/bin/python"))
        self.weights = Path(config["weights"]).expanduser().resolve()
        if not self.python.is_file() or not self.weights.is_dir():
            raise ValueError(
                "local_pi05 requires an existing Python executable and weights directory"
            )
        port = config["port"]
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("local_pi05 port must be between 1 and 65535")
        self.launch_config = config
        self.process = self.log = None
        super().__init__(
            ServiceSpec(
                "policy_http",
                {"endpoint": f"http://127.0.0.1:{port}", "timeout": config.get("timeout", 900)},
            )
        )

    def start(self):
        import socket
        import subprocess
        import time
        from pathlib import Path

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", self.launch_config["port"]))
        root = PROJECT_ROOT
        log_path = Path(self.launch_config["log"]).expanduser().resolve()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log = log_path.open("a")
        self.process = subprocess.Popen(
            [
                str(self.python),
                "-m",
                "robouse_rsi.cli.main",
                "serve",
                "pi05",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.launch_config["port"]),
                "--checkpoint",
                str(self.weights),
                "--device",
                self.launch_config.get("device", "cuda"),
            ],
            cwd=root,
            stdout=self.log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONPATH": str(root)},
        )
        super().start()
        deadline = time.monotonic() + float(self.launch_config.get("startup_timeout", 300))
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"pi05 exited; inspect {log_path}")
            try:
                if self.ready():
                    return
            except (RuntimeError, OSError):
                pass
            time.sleep(0.2)
        raise TimeoutError(f"pi05 startup timed out; inspect {log_path}")

    def close(self):
        from robouse_rsi.utils.process import stop_process

        stop_process(self.process)
        if self.log is not None:
            self.log.close()
        super().close()
