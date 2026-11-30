"""Knowledge access settings do not require a Python execution session."""

from pathlib import Path


def knowledge_settings(config):
    """Normalize legacy code-session paths at the configuration boundary."""
    code = config.get("code_session")
    settings = config.get("knowledge")
    if settings is None:
        if code is None:
            return None
        settings = {
            "root": code.get("knowledge_root"),
            "frozen_root": code.get("frozen_root"),
            "access": "write" if code.get("phase") == "playground" else "read",
            "publication": code.get("publication", "agent"),
        }
    elif code is not None:
        if {"knowledge_root", "frozen_root", "publication"} & code.keys():
            raise ValueError("Declare knowledge paths and publication in only one place")
        access = "write" if code.get("phase") == "playground" else "read"
        if not isinstance(settings, dict) or settings.get("access") != access:
            raise ValueError("Code phase disagrees with knowledge access")
    validate_knowledge(settings)
    return dict(settings)


def validate_knowledge(settings):
    if not isinstance(settings, dict) or set(settings) - {
        "root",
        "frozen_root",
        "access",
        "publication",
    }:
        raise ValueError("Invalid knowledge settings")
    if not all(isinstance(settings.get(k), str) and settings[k] for k in ("root", "frozen_root")):
        raise ValueError("Knowledge requires root and frozen_root")
    if settings.get("access") not in ("read", "write"):
        raise ValueError("Knowledge access must be read or write")
    if settings.get("publication", "agent") not in ("agent", "external"):
        raise ValueError("Invalid publication owner")
    root, frozen = (Path(settings[k]).resolve() for k in ("root", "frozen_root"))
    if root.is_relative_to(frozen) or frozen.is_relative_to(root):
        raise ValueError("Working and frozen knowledge must be separate")
