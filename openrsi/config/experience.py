"""Run-owned experience configuration, independent of filesystem mutation."""

from openrsi.components.memory.protocols.layered_files import safe_name


def validate_experience(settings):
    if set(settings) - {"root", "mode", "cell", "snapshot"}:
        raise ValueError("Unknown experience settings")
    if not isinstance(settings.get("root"), str) or not settings["root"]:
        raise ValueError("Experience needs a corpus root")
    mode = settings.get("mode", "evaluate")
    if mode not in ("evaluate", "explore"):
        raise ValueError("Experience mode must be evaluate or explore")
    if mode == "explore":
        safe_name(settings.get("cell"))
