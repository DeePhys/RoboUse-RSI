"""Own a configured adapter in a separate Python environment over local RPC."""

import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from robouse_rsi.core.services import CallContext, ServiceSpec
from robouse_rsi.integrations.configuration import settings
from robouse_rsi.integrations.transport.service import RPCAdapter
from robouse_rsi.utils.paths import PROJECT_ROOT
from robouse_rsi.utils.process import stop_process


class LocalAdapter(RPCAdapter):
    def __init__(self, spec):
        self.launch = settings(
            spec,
            {
                "python",
                "adapter",
                "settings",
                "methods",
                "port",
                "log",
                "timeout",
                "startup_timeout",
                "read_operations",
            },
            {"python", "adapter", "settings", "methods", "port", "log"},
        )
        if self.launch["adapter"] not in {"sam3", "sam3_transformers"}:
            raise ValueError("Only isolated perception adapters are supported here")
        port = self.launch["port"]
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid adapter port")
        self.process = self.log = self.config_path = None
        super().__init__(
            ServiceSpec(
                "http_rpc",
                {
                    "endpoint": f"http://127.0.0.1:{port}",
                    "methods": self.launch["methods"],
                    "read_operations": self.launch.get("read_operations", []),
                    "timeout": self.launch.get("timeout", 180),
                },
            )
        )

    def start(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", self.launch["port"]))
        log = Path(self.launch["log"])
        log.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".json", prefix="robouse-rsi-adapter-", delete=False
            ) as stream:
                json.dump(dict(self.launch), stream)
                self.config_path = Path(stream.name)
            self.log = log.open("a")
            self.process = subprocess.Popen(
                [
                    self.launch["python"],
                    "-m",
                    "robouse_rsi.cli.main",
                    "serve",
                    "adapter",
                    "--config",
                    str(self.config_path),
                ],
                cwd=PROJECT_ROOT,
                env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT)},
                stdout=self.log,
                stderr=subprocess.STDOUT,
            )
            super().start()
            deadline = time.monotonic() + float(self.launch.get("startup_timeout", 300))
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError(f"Adapter exited during startup: {log}")
                try:
                    if self.ready():
                        return
                except (OSError, RuntimeError):
                    pass
                time.sleep(0.2)
            raise TimeoutError(f"Adapter startup timed out: {log}")
        except BaseException:
            self.close()
            raise

    def close(self):
        super().close()
        stop_process(self.process)
        if self.log is not None:
            self.log.close()
        if self.config_path is not None:
            self.config_path.unlink(missing_ok=True)
        self.process = None


def serve_adapter(config):
    import threading

    from robouse_rsi.integrations.registry import builtin_registry
    from robouse_rsi.integrations.transport.http_rpc import HttpRpcServer

    adapter = builtin_registry().create(ServiceSpec(config["adapter"], config["settings"]))
    lock = threading.Lock()
    allowed = frozenset(config["methods"])
    if allowed - adapter.operations:
        raise ValueError("Requested methods are unsupported by the adapter")

    def dispatch(method, args, kwargs):
        if method == "healthz":
            return {"status": "ok" if adapter.ready() else "loading"}
        if method not in allowed or args:
            raise ValueError("Unsupported adapter RPC")
        with lock:
            return adapter.call(method, kwargs, {}, CallContext("remote", "local", "rpc"))

    server = None
    try:
        adapter.start()
        server = HttpRpcServer(("127.0.0.1", config["port"]), dispatch)
        server.serve_forever()
    finally:
        if server is not None:
            server.server_close()
        adapter.close()
