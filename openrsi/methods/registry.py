"""Explicit workflow registration and selected installed entry points."""

from collections.abc import Mapping
from importlib.metadata import entry_points

from openrsi.orchestration.workflows.agent import AgentWorkflow
from openrsi.orchestration.workflows.episode import EpisodeWorkflow
from openrsi.orchestration.workflows.exploration import ExplorationWorkflow
from openrsi.orchestration.workflows.native_policy import NativePolicyWorkflow
from openrsi.orchestration.workflows.shell_commands import ShellCommandWorkflow
from openrsi.orchestration.workflows.window_supervision import WindowSupervisionWorkflow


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
    from openrsi.methods.embodied_evo.workflow import EmbodiedEvoWorkflow
    from openrsi.methods.emerge.workflow import EmergeWorkflow
    from openrsi.orchestration.workflows.campaign import CampaignWorkflow
    from openrsi.orchestration.workflows.code_dialogue import CodeDialogueWorkflow
    from openrsi.orchestration.workflows.motion_planning import MotionPlanningWorkflow

    registry = MethodRegistry()
    registry.register("code_dialogue", CodeDialogueWorkflow)
    registry.register("campaign", CampaignWorkflow)
    registry.register("motion_planning", MotionPlanningWorkflow)
    from openrsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow

    registry.register("verified_agent", VerifiedAgentWorkflow)
    registry.register("emerge", EmergeWorkflow)
    registry.register("embodied_evo", EmbodiedEvoWorkflow)
    registry.register("agent", AgentWorkflow)
    registry.register("shell_commands", ShellCommandWorkflow)
    registry.register("native_policy", NativePolicyWorkflow)
    from openrsi.orchestration.workflows.robot_cells import RobotCellsWorkflow

    registry.register("robot_cells", RobotCellsWorkflow)
    registry.register("exploration", ExplorationWorkflow)
    registry.register("episode", EpisodeWorkflow)
    registry.register("window_supervision", WindowSupervisionWorkflow)
    return registry
