"""Dependency-free loader for composable runtime pipeline settings."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from openrsi.config.documents import load_mapping
from openrsi.context.strategies import DirectContextStrategy, ICLContextStrategy
from openrsi.detection.pipeline import MonitorPipeline, MonitorStrategy
from openrsi.intervention.pipeline import InterventionPipeline, InterventionStrategy
from openrsi.memory.episode import (
    AnchoredInteractionMemory,
    EpisodeInteractionMemory,
    InteractionMemory,
)
from openrsi.memory.memory_out.interaction import (
    RecentInteractionSelector,
    UniformInteractionSelector,
)


def _section(data: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


@dataclass(frozen=True)
class PipelineConfig:
    benchmark: Mapping[str, Any]
    agent: Mapping[str, Any]
    context: Mapping[str, Any]
    memory: Mapping[str, Any]
    monitor: Mapping[str, Any]
    intervention: Mapping[str, Any]
    run: Mapping[str, Any]
    services: Mapping[str, Any] = field(default_factory=dict)
    bindings: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> "PipelineConfig":
        source = Path(path).expanduser().resolve()
        data = load_mapping(source)
        if not isinstance(data, dict):
            raise ValueError("pipeline config must be a mapping")
        config = cls(
            benchmark=_section(data, "benchmark"),
            agent=_section(data, "agent"),
            context={"strategy": "icl", **_section(data, "context")},
            memory={"strategy": "full", **_section(data, "memory")},
            monitor=_section(data, "monitor"),
            intervention=_section(data, "intervention"),
            run=_section(data, "run"),
            services=_section(data, "services"),
            bindings=_section(data, "bindings"),
        )
        config.validate()
        return config

    def validate(self) -> None:
        from openrsi.services.config import parse_services

        parse_services(self.services, self.bindings)
        if not self.benchmark.get("name"):
            raise ValueError("benchmark.name is required")
        if not self.agent.get("policy_family"):
            raise ValueError("agent.policy_family is required")
        if not self.context.get("strategy"):
            raise ValueError("context.strategy is required")
        if not self.memory.get("strategy"):
            raise ValueError("memory.strategy is required")
        if self.context["strategy"] not in {"direct", "icl"}:
            raise ValueError("context.strategy must be direct or icl")
        strategy = self.memory["strategy"]
        if strategy not in {"full", "anchored", "recent", "uniform"}:
            raise ValueError("unknown memory strategy")
        if strategy == "full" and "capacity" in self.memory:
            raise ValueError("full memory does not sample history; omit memory.capacity")
        if self.context["strategy"] == "icl" and strategy not in {"full", "anchored"}:
            raise ValueError("ICL context requires full or anchored memory")
        monitor_mode = self.monitor.get("mode", "off")
        if monitor_mode not in ("off", "passive", "active"):
            raise ValueError("monitor.mode must be off, passive or active")
        capacity = self.memory.get("capacity", 0)
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 0:
            raise ValueError("memory.capacity must be a nonnegative integer")
        if strategy == "anchored" and capacity < 2:
            raise ValueError("anchored memory requires capacity >= 2")
        if monitor_mode == "off" and self.intervention.get("enabled", False):
            raise ValueError("intervention cannot be enabled when monitor.mode is off")

    def command_arguments(self) -> list[str]:
        arguments = [
            str(self.agent["policy_family"]),
            str(self.benchmark.get("episode", "smoke")),
        ]
        lanes = self.run.get("lanes")
        if lanes is not None:
            arguments.extend(("--lanes", str(lanes)))
        sim_gpus = self.run.get("sim_gpus")
        if sim_gpus is not None:
            arguments.extend(("--sim-gpus", str(sim_gpus)))
        arm = self.run.get("arm")
        if arm is not None:
            arguments.extend(("--arm", str(arm)))
        name = self.run.get("name")
        if name:
            arguments.extend(("--run", str(name)))
        return arguments

    def environment(self) -> dict[str, str]:
        monitor_mode = str(self.monitor.get("mode", "off"))
        intervention_enabled = bool(self.intervention.get("enabled", False))
        return {
            "ENGINE": str(self.agent.get("backend", "qwen")),
            "MODEL": str(self.agent.get("model", "qwen38")),
            "OPENRSI_BENCHMARK": str(self.benchmark["name"]),
            "OPENRSI_CONTEXT_STRATEGY": str(self.context["strategy"]),
            "OPENRSI_MEMORY_STRATEGY": str(self.memory["strategy"]),
            "OPENRSI_MEMORY_CAPACITY": str(self.memory.get("capacity", 0)),
            "OPENRSI_MONITOR_MODE": monitor_mode,
            "OPENRSI_INTERVENTION_ENABLED": "1" if intervention_enabled else "0",
            "SCREEN": "0" if monitor_mode == "off" else "1",
            "MAX_INTERVENTIONS": str(self.intervention.get("max_interventions", 0))
            if intervention_enabled
            else "0",
        }

    def build_context(self):
        strategy = self.context["strategy"]
        if strategy == "direct":
            return DirectContextStrategy()
        if strategy == "icl":
            return ICLContextStrategy(
                include_monitor_events=bool(self.context.get("include_monitor_events", False)),
                include_intervention_events=bool(
                    self.context.get("include_intervention_events", False)
                ),
            )
        raise ValueError(f"unknown context strategy: {strategy}")

    def build_memory(
        self, maximum: int | None = None, *, benchmark_protocol=None, context_protocol=None
    ):
        strategy = self.memory["strategy"]
        if strategy == "full":
            return InteractionMemory(
                maximum, benchmark_protocol=benchmark_protocol, context_protocol=context_protocol
            )
        if strategy == "anchored":
            return AnchoredInteractionMemory(
                int(self.memory["capacity"]),
                maximum,
                benchmark_protocol=benchmark_protocol,
                context_protocol=context_protocol,
            )
        if self.context["strategy"] == "icl" or context_protocol is not None:
            raise ValueError("ICL context requires full or anchored memory")
        if strategy == "uniform":
            selector = UniformInteractionSelector()
        elif strategy == "recent":
            selector = RecentInteractionSelector()
        else:
            raise ValueError(f"unknown memory strategy: {strategy}")
        return EpisodeInteractionMemory(
            selector, int(self.memory.get("capacity", 0)), benchmark_protocol=benchmark_protocol
        )

    def build_monitor(
        self, strategies: Mapping[str, MonitorStrategy] | None = None
    ) -> MonitorPipeline:
        registry = strategies or {}
        names = self.monitor.get("strategies", [])
        selected = tuple(registry[name] for name in names if name in registry)
        missing = [name for name in names if name not in registry]
        if missing:
            raise ValueError(f"unknown monitor strategies: {', '.join(missing)}")
        return MonitorPipeline(str(self.monitor.get("mode", "off")), selected)

    def build_intervention(
        self, strategies: Mapping[str, InterventionStrategy] | None = None
    ) -> InterventionPipeline:
        if not self.intervention.get("enabled", False):
            return InterventionPipeline()
        registry = strategies or {}
        names = self.intervention.get("strategies", [])
        selected = tuple(registry[name] for name in names if name in registry)
        missing = [name for name in names if name not in registry]
        if missing:
            raise ValueError(f"unknown intervention strategies: {', '.join(missing)}")
        return InterventionPipeline(selected)

    def build_services(self, registry=None):
        """Validate adapters/bindings without network I/O; start lazily on use."""
        from openrsi.services import ServiceRuntime, builtin_registry
        from openrsi.services.config import parse_services

        definitions, bindings = parse_services(self.services, self.bindings)
        return ServiceRuntime(definitions, bindings, registry or builtin_registry())
