"""Construct the history selector used by a running agent or policy."""

from robouse_rsi.config.memory_selection import selector_spec
from robouse_rsi.context.selection.trajectory import FullTrajectoryView
from robouse_rsi.utils.plugins import load_factory


def build_selector(settings, *, full_history=False):
    spec = selector_spec(settings)
    selector = load_factory(spec["factory"])(**spec.get("settings", {}))
    if any(not callable(getattr(selector, name, None)) for name in ("configure", "build")):
        raise ValueError("Memory selector must implement configure() and build()")
    if full_history and not isinstance(selector, FullTrajectoryView):
        raise ValueError("Control context compaction requires full memory input")
    selector.configure(settings.get("maximum"))
    return selector


def build_trajectory_selector(settings):
    """The tool-call replay facade also needs retention and statistics hooks."""
    selector = build_selector(settings)
    for name in ("schedule", "stats", "retains"):
        if not callable(getattr(selector, name, None)):
            raise ValueError(f"Trajectory selector must implement {name}()")
    for name in ("count", "fallback_interval", "retain_latest", "anchors"):
        if not hasattr(selector, name):
            raise ValueError(f"Trajectory selector must expose {name}")
    return selector


def build_index_selector(spec):
    spec = selector_spec({"selector": spec})
    selection = load_factory(spec["factory"])(**spec.get("settings", {}))
    if not callable(getattr(selection, "select_indices", None)):
        raise ValueError("Conversation selector must implement select_indices(records)")
    return selection
