"""Resolve declarations with load_method() or build a runner command with prepare_method()."""

from robouse_rsi.config.method.inheritance import merge
from robouse_rsi.config.method.prepare import PreparedMethod, prepare_method
from robouse_rsi.config.method.recipe import load_method

__all__ = ["PreparedMethod", "load_method", "merge", "prepare_method"]
