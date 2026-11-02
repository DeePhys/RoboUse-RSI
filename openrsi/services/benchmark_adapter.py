"""Functional environment role around an owned benchmark session."""

from openrsi.services.adapters import BaseAdapter, settings


class BenchmarkAdapter(BaseAdapter):
    operations = frozenset(
        {"reset", "observe", "execute", "episode_done", "result", "action_schema"}
    )
    read_operations = frozenset({"observe", "episode_done", "result", "action_schema"})
    exclusive = True

    def __init__(self, spec):
        self.config = settings(spec, {"name", "settings", "reset_options"}, {"name"})
        from openrsi.benchmark.loading import BENCHMARKS

        if self.config["name"] not in BENCHMARKS:
            raise ValueError("Unknown benchmark")
        self.session = None

    def start(self):
        from openrsi.benchmark.loading import load_benchmark

        self.session = load_benchmark(self.config["name"], settings=self.config.get("settings"))

    def call(self, operation, payload, options, context):
        if operation == "reset":
            return self.session.reset(
                **{**self.config.get("reset_options", {}), **(payload or {}), **options}
            )
        if options:
            raise ValueError("Only benchmark reset accepts options")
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
