"""OpenRSI singular-module alias for the configured primitive controller.

NumPy and simulator dependencies are loaded only when the controller is used.
"""
from importlib import import_module

__all__ = ["EnvHandle", "RecoveryPrimitives"]


def __getattr__(name: str):
    if name in __all__:
        return getattr(import_module(".primitives", __package__), name)
    raise AttributeError(name)
