"""Stable project paths, independent of caller module depth."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = PROJECT_ROOT / "robouse_rsi"


def external_assets():
    """Locate user-managed assets without downloading or modifying their contents."""
    override = os.environ.get("ROBOUSE_RSI_ASSETS")
    if override:
        return Path(override).expanduser().absolute()
    sibling = PROJECT_ROOT.parent / "RoboUse-RSI-assets"
    if (PROJECT_ROOT / ".git").is_dir() and sibling.is_dir():
        return sibling
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "robouse-rsi"


def package_resource(package, *parts):
    """Locate data in an installed or extended package without importing its implementation."""
    import sys
    from importlib.util import find_spec

    module = sys.modules.get(package)
    roots = getattr(module, "__path__", None)
    if roots is None:
        spec = find_spec(package)
        roots = spec.submodule_search_locations if spec is not None else None
    if not roots:
        raise FileNotFoundError(f"No package resources for {package}")
    candidates = [Path(root).joinpath(*parts) for root in roots]
    return next((path for path in candidates if path.is_file()), candidates[0])
