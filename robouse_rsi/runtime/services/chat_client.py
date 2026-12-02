"""Chat connection assembly and replica routing outside detection logic."""

import os
import time
from contextlib import contextmanager
from itertools import cycle
from threading import Lock

from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry


@contextmanager
def chat_service(endpoint, *, model="qwen38", timeout=120):
    with ServiceRuntime(
        {
            "model": ServiceSpec(
                "chat_http", {"endpoint": endpoint, "model": model, "timeout": timeout}
            )
        },
        {"review": RoleBinding("model", ("generate",))},
        builtin_registry(),
    ) as runtime:
        yield runtime.role("review")


class ReplicatedChatClient:
    def __init__(self, settings):
        self.settings = settings
        ports = settings.ports
        offset = os.getpid() % len(ports)
        self.ports, self.lock = cycle(ports[offset:] + ports[:offset]), Lock()

    def call(self, payload, *, operation="generate", **options):
        with self.lock:
            port = next(self.ports)
        started = time.monotonic()
        with chat_service(
            f"http://{self.settings.host}:{port}",
            model=self.settings.model,
            timeout=self.settings.timeout,
        ) as client:
            result = client.call(payload, operation=operation, **options)
        return {**result, "_transport": {"port": port, "elapsed_s": time.monotonic() - started}}
