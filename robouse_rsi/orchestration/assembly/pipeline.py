"""Construct pipeline algorithms from validated declarative configuration."""

from collections.abc import Mapping

from robouse_rsi.context.assembly.strategies import DirectContextStrategy, ICLContextStrategy
from robouse_rsi.context.memory.episode import (
    EpisodeInteractionMemory,
    InteractionMemory,
)
from robouse_rsi.context.selection.factory import build_selector
from robouse_rsi.context.selection.interaction import (
    RecentInteractionSelector,
    UniformInteractionSelector,
)
from robouse_rsi.evaluation.detection.pipeline import MonitorPipeline, MonitorStrategy
from robouse_rsi.orchestration.recovery.planning.pipeline import (
    InterventionPipeline,
    InterventionStrategy,
)


def build_context(config):
    strategy = config.context["strategy"]
    if strategy == "direct":
        return DirectContextStrategy()
    if strategy == "icl":
        return ICLContextStrategy(
            include_monitor_events=bool(config.context.get("include_monitor_events", False)),
            include_intervention_events=bool(
                config.context.get("include_intervention_events", False)
            ),
        )
    raise ValueError(f"unknown context strategy: {strategy}")


def build_memory(
    config, maximum: int | None = None, *, benchmark_protocol=None, context_protocol=None
):
    strategy = config.memory["strategy"]
    if strategy == "full":
        return InteractionMemory(
            maximum, benchmark_protocol=benchmark_protocol, context_protocol=context_protocol
        )
    if strategy == "anchored":
        return InteractionMemory(
            maximum,
            selection=build_selector(
                {
                    "strategy": "anchored",
                    "count": int(config.memory["capacity"]),
                    "maximum": maximum,
                }
            ),
            benchmark_protocol=benchmark_protocol,
            context_protocol=context_protocol,
        )
    if config.context["strategy"] == "icl" or context_protocol is not None:
        raise ValueError("ICL context requires full or anchored memory")
    if strategy == "uniform":
        selector = UniformInteractionSelector()
    elif strategy == "recent":
        selector = RecentInteractionSelector()
    else:
        raise ValueError(f"unknown memory strategy: {strategy}")
    return EpisodeInteractionMemory(
        selector, int(config.memory.get("capacity", 0)), benchmark_protocol=benchmark_protocol
    )


def build_monitor(
    config, strategies: Mapping[str, MonitorStrategy] | None = None
) -> MonitorPipeline:
    registry = strategies or {}
    names = config.monitor.get("strategies", [])
    selected = tuple(registry[name] for name in names if name in registry)
    missing = [name for name in names if name not in registry]
    if missing:
        raise ValueError(f"unknown monitor strategies: {', '.join(missing)}")
    return MonitorPipeline(str(config.monitor.get("mode", "off")), selected)


def build_intervention(
    config, strategies: Mapping[str, InterventionStrategy] | None = None
) -> InterventionPipeline:
    if not config.intervention.get("enabled", False):
        return InterventionPipeline()
    registry = strategies or {}
    names = config.intervention.get("strategies", [])
    selected = tuple(registry[name] for name in names if name in registry)
    missing = [name for name in names if name not in registry]
    if missing:
        raise ValueError(f"unknown intervention strategies: {', '.join(missing)}")
    return InterventionPipeline(selected)
