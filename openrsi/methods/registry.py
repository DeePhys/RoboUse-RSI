"""Explicit workflow registration and selected installed entry points."""

from collections.abc import Mapping
from importlib.metadata import entry_points

from openrsi.methods.workflows.agent import AgentWorkflow
from openrsi.methods.workflows.episode import EpisodeWorkflow
from openrsi.methods.workflows.exploration import ExplorationWorkflow
from openrsi.methods.workflows.hexashell import HexaShellWorkflow
from openrsi.methods.workflows.pyrualean import PyRUALeanWorkflow
from openrsi.methods.workflows.window_supervision import WindowSupervisionWorkflow


class MethodRegistry:
    def __init__(self):
        self._factories = {}

    def register(self, name, factory):
        if not isinstance(name, str) or not name or name in self._factories:
            raise ValueError(f"Invalid or duplicate method: {name}")
        self._factories[name] = factory

    def build(self, specification=None, *, context_kind):
        spec = specification if specification is not None else {"name": context_kind}
        if not isinstance(spec, Mapping) or set(spec) - {"name", "settings"}:
            raise ValueError("method requires name and optional settings")
        name, settings = spec.get("name"), spec.get("settings", {})
        if not isinstance(name, str) or not isinstance(settings, Mapping):
            raise ValueError("method name must be a string and settings must be an object")
        factory = self._factories.get(name)
        if factory is None:
            matches = list(entry_points(group="openrsi.methods", name=name))
            if len(matches) != 1:
                raise ValueError(f"Unknown or ambiguous method: {name}")
            factory = matches[0].load()
        method = factory(**dict(settings))
        if getattr(method, "context_kind", None) != context_kind or not callable(
            getattr(method, "run", None)
        ):
            raise ValueError(
                f"Method {name} requires a different runtime context than {context_kind}"
            )
        return method


def builtin_methods():
    registry = MethodRegistry()
    registry.register("agent", AgentWorkflow)
    registry.register("hexashell", HexaShellWorkflow)
    registry.register("pyrualean", PyRUALeanWorkflow)
    registry.register("exploration", ExplorationWorkflow)
    registry.register("episode", EpisodeWorkflow)
    registry.register("window_supervision", WindowSupervisionWorkflow)
    return registry
