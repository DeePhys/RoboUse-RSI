"""Built-in adapters reuse existing inference and simulator wire contracts."""

from __future__ import annotations

import os
import threading
from copy import deepcopy
from urllib.parse import urlsplit

from openrsi.core.ports import EnvironmentCodec
from openrsi.services.core import AdapterRegistry


class BaseAdapter:
    operations = frozenset()
    read_operations = frozenset()
    exclusive = False

    def start(self):
        pass

    def ready(self):
        return True

    def close(self):
        pass


def settings(spec, allowed, required=()):
    values = dict(spec.settings)
    if set(values) - set(allowed):
        raise ValueError(f"{spec.adapter}: unknown settings {sorted(set(values) - set(allowed))}")
    for key in required:
        if not values.get(key):
            raise ValueError(f"{spec.adapter}: {key} is required")
    return values


def endpoint(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("endpoint must be an HTTP(S) URL without embedded credentials")
    return value.rstrip("/")


class ChatAdapter(BaseAdapter):
    """Stateless chat-completions transport; callers own prompts and memory."""

    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(
            spec, {"endpoint", "model", "api_key_env", "timeout"}, {"endpoint", "model"}
        )
        self.url = endpoint(self.config["endpoint"])
        self.url += "/chat/completions" if self.url.endswith("/v1") else "/v1/chat/completions"
        self.headers = {}

    def start(self):
        name = self.config.get("api_key_env")
        if name:
            key = os.environ.get(name)
            if not key:
                raise ValueError(f"missing credential environment variable: {name}")
            self.headers = {"Authorization": f"Bearer {key}"}

    def call(self, operation, payload, options, context):
        import requests

        if not isinstance(payload, list):
            raise TypeError("generate requires a list of chat messages")
        if set(options) & {"model", "messages", "stream"}:
            raise ValueError("model/messages/stream cannot be overridden by a role profile")
        response = requests.post(
            self.url,
            json={"model": self.config["model"], "messages": payload, **options},
            headers=dict(self.headers),
            timeout=float(self.config.get("timeout", 120)),
        )
        response.raise_for_status()
        return response.json()

    def close(self):
        self.headers.clear()


class JudgeAdapter(BaseAdapter):
    """Existing script-backed judge client with role/session-scoped continuation."""

    operations = frozenset({"generate"})

    def __init__(self, spec):
        self.config = settings(
            spec,
            {"engine", "model", "effort", "timeout", "retries", "api_key_env", "endpoint", "proxy"},
        )
        if self.config.get("engine", "qwen") not in {"qwen", "api"}:
            raise ValueError("judge engine must be qwen or api")
        if self.config.get("engine", "qwen") == "qwen" and (
            self.config.get("api_key_env") or self.config.get("endpoint") or "proxy" in self.config
        ):
            raise ValueError(
                "Qwen judge uses QWEN_HOST/QWEN_PORTS; use chat_http for configured endpoints"
            )
        if self.config.get("endpoint"):
            endpoint(self.config["endpoint"])
        self.sessions = {}
        self.environment = {}

    def start(self):
        if self.config.get("endpoint"):
            self.environment["OPENAI_RESPONSES_URL"] = self.config["endpoint"]
        # The old script defaults to a local proxy; managed API connections use
        # an explicitly configured proxy, with direct access as the default.
        self.environment["OPENAI_PROXY"] = self.config.get("proxy", "")
        name = self.config.get("api_key_env")
        if name:
            value = os.environ.get(name)
            if not value:
                raise ValueError(f"missing credential environment variable: {name}")
            # Pass credentials in the child environment, never in argv.
            self.environment["OPENAI_API_KEY"] = value

    def call(self, operation, payload, options, context):
        from dataclasses import replace

        from openrsi.services.judge_contracts import SessionInput
        from openrsi.services.llm_client import LLMClient

        if not isinstance(payload, SessionInput) or payload.session_id is not None:
            raise ValueError(
                "judge payload must be SessionInput without session_id; use continue_session"
            )
        opts = dict(options)
        output = opts.pop("output")
        continuation = opts.pop("continue_session", False)
        think = opts.pop("think", False)
        if set(opts) - {"effort", "timeout", "retries"}:
            raise ValueError("unknown judge role options")
        key = (context.role, context.session)
        if continuation:
            payload = replace(payload, session_id=self.sessions.get(key))
        config = {
            k: v for k, v in self.config.items() if k not in {"api_key_env", "endpoint", "proxy"}
        }
        client = LLMClient(**{**config, **opts}, environment=self.environment)
        response = client.complete(payload, output=output, think=think)
        if response.get("session_id"):
            self.sessions[key] = response["session_id"]
        return response

    def close(self):
        self.sessions.clear()
        self.environment.clear()


class PolicyHTTPAdapter(BaseAdapter):
    """Compatibility with existing Cosmos binary inference endpoints."""

    operations = frozenset({"predict_actions"})

    def __init__(self, spec):
        self.config = settings(spec, {"endpoint", "timeout", "retries"}, {"endpoint"})
        self.endpoint = endpoint(self.config["endpoint"])
        self.client = None

    def start(self):
        from openrsi.services.inference.client import CosmosPolicyClient

        self.client = CosmosPolicyClient(
            self.endpoint,
            timeout_seconds=float(self.config.get("timeout", 900)),
            retries=int(self.config.get("retries", 1)),
        )

    def ready(self):
        from openrsi.services.inference.client import CosmosPolicyClient

        return bool(CosmosPolicyClient(self.endpoint, timeout_seconds=2, retries=0).health())

    def call(self, operation, payload, options, context):
        if options:
            raise ValueError("Inference options belong in InferenceRequest")
        return self.client.infer_request(payload)

    def close(self):
        self.client = None


class LocalPi05Adapter(PolicyHTTPAdapter):
    """Legacy binary endpoint around the registered OpenRSI pi05 model."""

    def __init__(self, spec):
        from pathlib import Path

        from openrsi.services.core import ServiceSpec

        config = settings(
            spec,
            {"python", "weights", "device", "port", "timeout", "startup_timeout", "log"},
            {"weights", "port", "log"},
        )
        self.python = Path(
            config.get("python", Path(__file__).resolve().parents[2] / ".venv/bin/python")
        )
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
        root = Path(__file__).resolve().parents[2]
        log_path = Path(self.launch_config["log"]).expanduser().resolve()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log = log_path.open("a")
        self.process = subprocess.Popen(
            [
                str(self.python),
                "-m",
                "openrsi.cli.main",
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
        from openrsi.services.process import stop_process

        stop_process(self.process)
        if self.log is not None:
            self.log.close()
        super().close()


class RPCAdapter(BaseAdapter):
    """Existing OpenRSI HTTP RPC; method names are explicitly allowlisted."""

    def __init__(self, spec):
        self.config = settings(
            spec,
            {"endpoint", "methods", "read_operations", "exclusive", "timeout"},
            {"endpoint", "methods"},
        )
        self.endpoint = endpoint(self.config["endpoint"])
        methods = self.config["methods"]
        if not isinstance(methods, list) or not all(isinstance(m, str) and m for m in methods):
            raise ValueError("RPC methods must be a list of method names")
        self.operations = frozenset(methods)
        self.read_operations = frozenset(self.config.get("read_operations", []))
        if self.read_operations - self.operations:
            raise ValueError("RPC read_operations must be declared methods")
        self.exclusive = bool(self.config.get("exclusive", True))
        self.client = None

    def start(self):
        from openrsi.services.http_rpc import HttpRpcClient

        self.client = HttpRpcClient(self.endpoint)

    def ready(self):
        return self.client.call("healthz", timeout_s=2).get("status") == "ok"

    def call(self, operation, payload, options, context):
        return self.client.call(
            operation,
            kwargs={**(payload or {}), **options},
            timeout_s=float(self.config.get("timeout", 1800)),
        )

    def close(self):
        # Attached remote services are not owned by this runtime.
        self.client = None


class ObjectAdapter(BaseAdapter):
    """Register explicit in-process operations, without dynamic method exposure."""

    def __init__(
        self, handlers, *, exclusive=False, read_operations=(), close=None, thread_bound=False
    ):
        self.handlers = dict(handlers)
        self.operations = frozenset(handlers)
        self.exclusive = exclusive
        self.read_operations = frozenset(read_operations)
        if self.read_operations - self.operations:
            raise ValueError("read_operations must be declared operations")
        self._close = close
        self.thread_id = threading.get_ident() if thread_bound else None

    def call(self, operation, payload, options, context):
        if self.thread_id is not None and threading.get_ident() != self.thread_id:
            raise RuntimeError("simulator calls must stay on the thread that created the adapter")
        return self.handlers[operation](payload, **options)

    def close(self):
        if self._close:
            self._close()


class EnvironmentAdapter(ObjectAdapter):
    """Normalize an already-created official environment using its existing codec.

    Creation/reset task settings stay with the benchmark owner. This service
    prevents model roles from accessing privileged lifecycle operations by default.
    """

    def __init__(self, environment, codec: EnvironmentCodec, *, owns_environment=False):
        super().__init__(
            {
                "reset": lambda payload: codec.reset(environment, **(payload or {})),
                "observe": lambda _: deepcopy(codec.observe(environment)),
                "execute": lambda action: codec.execute(environment, action),
                "episode_done": lambda _: codec.episode_done(environment),
                "result": lambda _: codec.result(environment),
                "action_schema": lambda _: codec.action_schema(environment),
            },
            exclusive=True,
            read_operations={"observe", "episode_done", "result", "action_schema"},
            close=environment.close if owns_environment else None,
            thread_bound=True,
        )


def builtin_registry():
    from openrsi.services.benchmark_adapter import BenchmarkAdapter
    from openrsi.services.codex import CodexActionAdapter
    from openrsi.services.codex_structured import CodexStructuredAdapter
    from openrsi.services.model_adapter import LocalPolicyAdapter, PolicyAdapter
    from openrsi.services.structured_chat import StructuredChatAdapter

    registry = AdapterRegistry()
    for name, adapter in {
        "chat_http": ChatAdapter,
        "structured_chat": StructuredChatAdapter,
        "codex_actions": CodexActionAdapter,
        "codex_structured": CodexStructuredAdapter,
        "judge": JudgeAdapter,
        "policy_http": PolicyHTTPAdapter,
        "local_pi05": LocalPi05Adapter,
        "policy_rpc": PolicyAdapter,
        "local_policy": LocalPolicyAdapter,
        "benchmark": BenchmarkAdapter,
        "http_rpc": RPCAdapter,
    }.items():
        registry.register(name, adapter)
    return registry
