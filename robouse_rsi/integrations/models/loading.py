"""Lazy native model loading; workflow assembly belongs to runtime."""

from __future__ import annotations

import importlib
from collections.abc import Mapping

from robouse_rsi.config.policies import POLICIES, ModelDefinition  # noqa: F401
from robouse_rsi.integrations.models.policy import PolicyModel

MODELS = {name: entry for name, entry in POLICIES.items() if entry.kind == "model"}


def definition(name):
    if name not in MODELS:
        raise ValueError(f"Unknown native model {name!r}; available: {', '.join(MODELS)}")
    return MODELS[name]


def load_model(name, settings: Mapping | None = None, *, benchmark=None):
    entry = definition(name)
    if benchmark is not None and benchmark not in entry.benchmarks:
        raise ValueError(f"Model {name} supports {entry.benchmarks}, not {benchmark!r}")
    module, factory = entry.factory.split(":")
    model = getattr(importlib.import_module(module), factory)(dict(settings or {}))
    if not isinstance(model, PolicyModel):
        close = getattr(model, "close", None)
        if callable(close):
            close()
        raise TypeError(f"Model {name} does not implement the RoboUse-RSI policy lifecycle")
    return model
