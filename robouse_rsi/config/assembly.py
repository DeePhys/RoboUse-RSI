"""Validate optional Python assembly without constructing runtime resources."""

from robouse_rsi.utils.plugins import load_factory


def validate_assembly(spec):
    if not isinstance(spec, dict) or set(spec) - {"factory", "settings"}:
        raise ValueError("assembly requires a factory and optional settings")
    if not isinstance(spec.get("factory"), str) or not isinstance(spec.get("settings", {}), dict):
        raise ValueError("assembly requires a factory string and settings object")
    if set(spec.get("settings", {})) & {"config", "services", "directory", "workflow", "session"}:
        raise ValueError("Assembly settings cannot replace runtime arguments")
    load_factory(spec["factory"])
