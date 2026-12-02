"""Uniform environment lifecycle around native benchmark objects."""

from __future__ import annotations

import threading
from typing import Protocol

from robouse_rsi.core.ports import EnvironmentCodec


class BenchmarkTools(Protocol):
    """Optional native operations sharing the environment's episode and thread."""

    operations: frozenset[str]
    read_operations: frozenset[str]

    def reset(self) -> None: ...
    def call(self, operation: str, payload: dict): ...


class BenchmarkSession:
    """Own a native environment and its optional tools on the thread that created the session."""

    def __init__(
        self, name, environment, codec: EnvironmentCodec, *, tools: BenchmarkTools | None = None
    ):
        self.name, self.environment, self.codec = name, environment, codec
        self._tools = tools
        self._thread = threading.get_ident()
        self._closed = False

    def _check(self):
        if self._closed:
            raise RuntimeError("Benchmark session is closed")
        if threading.get_ident() != self._thread:
            raise RuntimeError("Simulator operations must stay on their creating thread")

    def reset(self, **options):
        self._check()
        if self._tools is not None:
            self._tools.reset()
        self.codec.reset(self.environment, **options)
        return self.observe()

    def observe(self):
        self._check()
        return self.codec.observe(self.environment)

    def native_observation(self):
        """Explicit native-model input access; excluded from public environment services."""
        self._check()
        reader = getattr(self.codec, "native_observation", None)
        if reader is None:
            raise NotImplementedError("This adapter does not expose native policy observations")
        return reader(self.environment)

    def execute(self, actions):
        self._check()
        return self.codec.execute(self.environment, actions)

    def is_done(self):
        self._check()
        return self.codec.episode_done(self.environment)

    def result(self):
        self._check()
        return self.codec.result(self.environment)

    def action_schema(self):
        self._check()
        return self.codec.action_schema(self.environment)

    def call_tool(self, operation, payload):
        self._check()
        if self._tools is None or operation not in self._tools.operations:
            raise ValueError(f"Unsupported environment operation: {operation}")
        return self._tools.call(operation, payload)

    def close(self):
        if not self._closed:
            self._check()
            try:
                self.environment.close()
            finally:
                self._tools = None
                self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
