"""Expose an owned benchmark session through a named service."""

from robouse_rsi.config.benchmarks import definition
from robouse_rsi.core.services import BaseAdapter
from robouse_rsi.integrations.benchmarks.loading import load_benchmark
from robouse_rsi.integrations.configuration import settings
from robouse_rsi.utils.plugins import load_factory


class BenchmarkAdapter(BaseAdapter):
    operations = frozenset(
        {"reset", "observe", "execute", "episode_done", "result", "action_schema"}
    )
    read_operations = frozenset({"observe", "episode_done", "result", "action_schema"})
    exclusive = True

    def __init__(self, spec):
        self.config = settings(spec, {"name", "settings", "reset_options"}, {"name"})
        backend = definition(self.config["name"])
        if backend.tools:
            tools = load_factory(backend.tools)
            self.operations |= tools.operations
            self.read_operations |= tools.read_operations
        self.session = None

    def start(self):
        if self.session is None:
            self.session = load_benchmark(self.config["name"], settings=self.config.get("settings"))

    def call(self, operation, payload, options, context):
        session = self.session
        if session is None:
            raise RuntimeError("Benchmark session is not open")
        if operation == "reset":
            return session.reset(
                **{**self.config.get("reset_options", {}), **(payload or {}), **options}
            )
        if options:
            raise ValueError("Only benchmark reset accepts options")
        if operation == "execute":
            return session.execute(payload)
        methods = {
            "observe": session.observe,
            "episode_done": session.is_done,
            "result": session.result,
            "action_schema": session.action_schema,
        }
        if operation in methods:
            return methods[operation]()
        return session.call_tool(operation, payload or {})

    def close(self):
        if self.session is not None:
            self.session.close()
            self.session = None
