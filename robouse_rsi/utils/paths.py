"""Stable project paths, independent of caller module depth."""

import os
from functools import lru_cache
from importlib.metadata import distribution
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = PROJECT_ROOT / "robouse_rsi"


@lru_cache(maxsize=1)
def bundled_root():
    """Locate the bundled runtime manifests in a checkout or installation."""
    marker = Path("assets/manifests/task-packs.json")
    if (PROJECT_ROOT / "pyproject.toml").is_file() and (PROJECT_ROOT / marker).is_file():
        return PROJECT_ROOT
    # pip --target places shared data beside the package.
    shared = PROJECT_ROOT / "share/robouse-rsi"
    if (shared / marker).is_file():
        return shared
    # RECORD locates the actual installation prefix, including user installs.
    dist = distribution("RoboUse-RSI")
    suffix = ("share", "robouse-rsi", *marker.parts)
    for entry in dist.files or ():
        if entry.parts[-len(suffix) :] == suffix:
            index = Path(dist.locate_file(entry))
            if index.is_file():
                return index.resolve().parents[len(marker.parts) - 1]
    raise FileNotFoundError("RoboUse-RSI shared resources are missing from this installation")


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
