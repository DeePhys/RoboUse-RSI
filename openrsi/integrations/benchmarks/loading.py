"""Owned benchmark factories. Only simulator/task implementations are external."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

from openrsi.utils.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT
BENCHMARKS = ("robocasa", "robodojo", "robotwin", "libero_pro", "libero")


def benchmark_root(name):
    defaults = {
        "robocasa": "RoboCasa",
        "robodojo": "RoboDojo",
        "robotwin": "RoboTwin",
        "libero_pro": "liberopro-reference",
        "libero": "libero-reference",
    }
    if name not in defaults:
        raise ValueError(f"Unknown benchmark: {name}; available: {', '.join(BENCHMARKS)}")
    return (
        Path(os.environ.get(f"{name.upper()}_ROOT", ROOT / "third_party" / defaults[name]))
        .expanduser()
        .resolve()
    )


def configure_imports(name):
    root = benchmark_root(name)
    if name != "robocasa":
        if not root.is_dir():
            raise FileNotFoundError(root)
        paths = [str(root)]
        if name == "robodojo":
            # Only the native transport definition is imported; no policy is loaded.
            paths += [str(root / "XPolicyLab")]
        if name == "robotwin":
            paths += [str(root / "description/utils"), str(root / "envs/curobo/src")]
        sys.path[:] = paths + [p for p in sys.path if p not in paths]
    return root


def create_environment(name, *, settings=None, **kwargs):
    """Create a native environment while preserving its benchmark semantics.

    RoboCasa settings are the official robosuite.make keyword arguments.
    RoboDojo requires its processed config and an already-running SimulationApp.
    RoboTwin accepts task_name; setup_demo remains an episode reset operation.
    """
    if name == "libero_pro":
        from openrsi.integrations.benchmarks.libero import LiberoEnvironment

        return LiberoEnvironment(**{**dict(settings or {}), **kwargs})
    configure_imports(name)
    values = {**dict(settings or {}), **kwargs}
    if name == "libero":
        from openrsi.integrations.benchmarks.libero_standard import StandardLiberoEnvironment

        return StandardLiberoEnvironment(**values)
    if name == "robocasa":
        importlib.import_module("robocasa")  # registers tasks with robosuite
        return importlib.import_module("robosuite").make(**values)
    if name == "robodojo":
        from openrsi.integrations.benchmarks.robodojo_adapter import create_environment as create

        return create(**values)
    task_name = values.pop("task_name")
    if values:
        raise ValueError("RoboTwin constructor takes task_name; pass scene settings to reset")
    if not isinstance(task_name, str) or not task_name.isidentifier():
        raise ValueError("Invalid RoboTwin task name")
    return getattr(importlib.import_module(f"envs.{task_name}"), task_name)()


def load_benchmark(name, *, settings=None, codec=None, **kwargs):
    """Return the same owned lifecycle for any registered benchmark."""
    from openrsi.integrations.benchmarks.protocol import BenchmarkSession

    if codec is None:
        if name == "libero_pro":
            from openrsi.integrations.benchmarks.codecs.libero import LiberoCodec

            codec = LiberoCodec()
        elif name == "libero":
            from openrsi.integrations.benchmarks.libero_standard import StandardLiberoCodec

            codec = StandardLiberoCodec()
        elif name == "robocasa":
            from openrsi.integrations.benchmarks.codecs.robocasa import RoboCasaCodec

            codec = RoboCasaCodec()
        elif name == "robodojo":
            from openrsi.integrations.benchmarks.codecs.robodojo import RoboDojoCodec

            codec = RoboDojoCodec()
        elif name == "robotwin":
            from openrsi.integrations.benchmarks.codecs.robotwin import RoboTwinCodec

            codec = RoboTwinCodec(action_type="qpos")
        else:
            raise ValueError(f"Unknown benchmark: {name}")
    return BenchmarkSession(name, create_environment(name, settings=settings, **kwargs), codec)
