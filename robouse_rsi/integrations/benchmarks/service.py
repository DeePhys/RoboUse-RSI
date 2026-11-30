"""Functional environment role around an owned benchmark session."""

from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.configuration import settings


class BenchmarkAdapter(BaseAdapter):
    operations = frozenset(
        {"reset", "observe", "execute", "episode_done", "result", "action_schema"}
    )
    read_operations = frozenset({"observe", "episode_done", "result", "action_schema"})
    exclusive = True

    def __init__(self, spec):
        self.config = settings(spec, {"name", "settings", "reset_options"}, {"name"})
        from robouse_rsi.integrations.benchmarks.loading import BENCHMARKS

        if self.config["name"] not in BENCHMARKS:
            raise ValueError("Unknown benchmark")
        self.session = None
        self.bridge = None
        if self.config["name"] == "libero_pro":
            from robouse_rsi.integrations.benchmarks.control.libero_bridge import (
                READ,
                LiberoPrimitiveBridge,
            )

            self.operations |= LiberoPrimitiveBridge.operations | {"execution_trace"}
            self.read_operations |= frozenset(READ) | {"execution_trace"}

    def start(self):
        from robouse_rsi.integrations.benchmarks.loading import load_benchmark

        self.session = load_benchmark(self.config["name"], settings=self.config.get("settings"))

        if self.config["name"] == "libero_pro":
            from robouse_rsi.integrations.benchmarks.control.libero_bridge import (
                LiberoPrimitiveBridge,
            )

            self.bridge = LiberoPrimitiveBridge(self.session.environment)

    def call(self, operation, payload, options, context):
        if operation == "reset":
            if self.bridge is not None:
                self.bridge.records.clear()
            return self.session.reset(
                **{**self.config.get("reset_options", {}), **(payload or {}), **options}
            )
        if options:
            raise ValueError("Only benchmark reset accepts options")
        if operation == "execution_trace" and self.bridge is not None:
            env = self.session.environment
            return {
                "identity": env.identity,
                "initial_observation": env.initial_observation,
                "transitions": env.frames,
                "result": self.session.result(),
            }
        if self.bridge is not None and operation in self.bridge.operations:
            return self.bridge.call(operation, payload or {})
        if operation == "execute":
            return self.session.execute(payload)
        methods = {
            "observe": self.session.observe,
            "episode_done": self.session.is_done,
            "result": self.session.result,
            "action_schema": self.session.action_schema,
        }
        if operation not in methods:
            raise ValueError(f"Unsupported environment operation: {operation}")
        return methods[operation]()

    def close(self):
        if self.session is not None:
            self.session.close()
            self.session = None
