"""Dependency-free loader for composable runtime pipeline settings."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from robouse_rsi.config.documents import load_mapping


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
    def load(cls, path: str | Path) -> PipelineConfig:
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
        from robouse_rsi.config.services import parse_services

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
            arguments.extend(("--experiment-name", str(name)))
        return arguments

    def environment(self) -> dict[str, str]:
        monitor_mode = str(self.monitor.get("mode", "off"))
        intervention_enabled = bool(self.intervention.get("enabled", False))
        return {
            "ENGINE": str(self.agent.get("backend", "qwen")),
            "MODEL": str(self.agent.get("model", "qwen38")),
            "ROBOUSE_RSI_BENCHMARK": str(self.benchmark["name"]),
            "ROBOUSE_RSI_CONTEXT_STRATEGY": str(self.context["strategy"]),
            "ROBOUSE_RSI_MEMORY_STRATEGY": str(self.memory["strategy"]),
            "ROBOUSE_RSI_MEMORY_CAPACITY": str(self.memory.get("capacity", 0)),
            "ROBOUSE_RSI_MONITOR_MODE": monitor_mode,
            "ROBOUSE_RSI_INTERVENTION_ENABLED": "1" if intervention_enabled else "0",
            "SCREEN": "0" if monitor_mode == "off" else "1",
            "MAX_INTERVENTIONS": str(self.intervention.get("max_interventions", 0))
            if intervention_enabled
            else "0",
        }
