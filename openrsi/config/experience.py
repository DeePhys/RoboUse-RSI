"""Run-owned experience configuration, independent of filesystem mutation."""

from openrsi.components.memory.protocols.layered_files import safe_name


def validate_experience(settings):
    if set(settings) - {"root", "mode", "cell", "snapshot", "initialize_empty"}:
        raise ValueError("Unknown experience settings")
    if not isinstance(settings.get("root"), str) or not settings["root"]:
        raise ValueError("Experience needs a corpus root")
    if type(settings.get("initialize_empty", False)) is not bool:
        raise ValueError("initialize_empty must be boolean")
    if settings.get("initialize_empty") and settings.get("snapshot") is not None:
        raise ValueError("A pinned corpus cannot be initialized as empty")
    mode = settings.get("mode", "evaluate")
    if mode not in ("evaluate", "explore"):
        raise ValueError("Experience mode must be evaluate or explore")
    if mode == "explore":
        safe_name(settings.get("cell"))
