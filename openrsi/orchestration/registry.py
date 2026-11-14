"""Build workflows from registered names, Python factories or installed plugins."""

from collections.abc import Callable, Mapping
from importlib import import_module
from importlib.metadata import entry_points
from typing import Any

from openrsi.core.workflows import Workflow
from openrsi.orchestration.workflows.agent import AgentWorkflow
from openrsi.orchestration.workflows.episode import EpisodeWorkflow
from openrsi.orchestration.workflows.exploration import ExplorationWorkflow
from openrsi.orchestration.workflows.native_policy import NativePolicyWorkflow
from openrsi.orchestration.workflows.shell_commands import ShellCommandWorkflow


class MethodRegistry:
    def __init__(self) -> None:
        self._factories: dict[str, Callable[..., Workflow] | str] = {}

    def register(self, name: str, factory: Callable[..., Workflow] | str) -> None:
        if not isinstance(name, str) or not name or name in self._factories:
            raise ValueError(f"Invalid or duplicate method: {name}")
        if not callable(factory) and not isinstance(factory, str):
            raise TypeError(f"Method factory must be callable: {name}")
        self._factories[name] = factory

    def build(
        self, specification: Mapping[str, Any] | None = None, *, context_kind: str
    ) -> Workflow:
        spec = specification if specification is not None else {"name": context_kind}
        if not isinstance(spec, Mapping) or set(spec) - {"name", "settings"}:
            raise ValueError("method requires name and optional settings")
        name, settings = spec.get("name"), spec.get("settings", {})
        if not isinstance(name, str) or not name or not isinstance(settings, Mapping):
            raise ValueError("method name must be a string and settings must be an object")
        factory = self._resolve(name)
        method = factory(**dict(settings))
        if getattr(method, "context_kind", None) != context_kind or not callable(
            getattr(method, "run", None)
        ):
            raise ValueError(
                f"Method {name} requires a different runtime context than {context_kind}"
            )
        return method

    def _resolve(self, name: str) -> Callable[..., Workflow]:
        if name in self._factories:
            factory = self._factories[name]
            if isinstance(factory, str):
                from openrsi.utils.plugins import load_factory

                return load_factory(factory)
            return factory
        if ":" in name:
            module_name, separator, attribute = name.partition(":")
            if (
                not separator
                or not attribute.isidentifier()
                or not all(part.isidentifier() for part in module_name.split("."))
            ):
                raise ValueError("Method factory must have the form package.module:factory")
            module = import_module(module_name)
            factory = getattr(module, attribute, None)
            if not callable(factory):
                raise ValueError(f"Method factory is not callable: {name}")
            return factory
        matches = list(entry_points(group="openrsi.methods", name=name))
        if len(matches) != 1:
            raise ValueError(f"Unknown or ambiguous method: {name}")
        factory = matches[0].load()
        if not callable(factory):
            raise ValueError(f"Method factory is not callable: {name}")
        return factory


def builtin_methods():
    from openrsi.orchestration.workflows.campaign import CampaignWorkflow
    from openrsi.orchestration.workflows.code_dialogue import CodeDialogueWorkflow
    from openrsi.orchestration.workflows.motion_planning import MotionPlanningWorkflow

    registry = MethodRegistry()
    registry.register("code_dialogue", CodeDialogueWorkflow)
    registry.register("campaign", CampaignWorkflow)
    registry.register("motion_planning", MotionPlanningWorkflow)
    from openrsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow

    registry.register("verified_agent", VerifiedAgentWorkflow)
    registry.register("emerge", "openrsi.methods.emerge_policy.workflow:EmergeWorkflow")
    registry.register("embodied_evo", AgentWorkflow)
    registry.register("agent", AgentWorkflow)
    registry.register("shell_commands", ShellCommandWorkflow)
    registry.register("native_policy", NativePolicyWorkflow)
    from openrsi.orchestration.workflows.robot_cells import RobotCellsWorkflow

    registry.register("robot_cells", RobotCellsWorkflow)
    registry.register("exploration", ExplorationWorkflow)
    registry.register("episode", EpisodeWorkflow)
    registry.register(
        "window_supervision",
        "openrsi.orchestration.workflows.window_supervision:WindowSupervisionWorkflow",
    )
    return registry
