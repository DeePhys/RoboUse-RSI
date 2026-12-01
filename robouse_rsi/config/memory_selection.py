"""Resolve a memory selector; old strategy names remain configuration aliases."""

from robouse_rsi.utils.plugins import canonical_factory_path, load_factory

SELECTORS = {
    "full": "robouse_rsi.context.selection.trajectory:FullTrajectoryView",
    "recent": "robouse_rsi.context.selection.recent:RecentInteractionView",
    "anchored": "robouse_rsi.methods.robo_icl.memory:AnchoredTrajectoryView",
}


def selector_spec(settings):
    if not isinstance(settings, dict):
        raise ValueError("memory settings must be an object")
    if "selector" in settings:
        if set(settings) - {"selector", "maximum"}:
            raise ValueError("Choose selector or legacy memory strategy settings")
        spec = settings["selector"]
    else:
        if set(settings) - {"strategy", "count", "maximum"}:
            raise ValueError("Unknown memory settings")
        strategy = settings.get("strategy", "full")
        if strategy not in SELECTORS:
            raise ValueError("memory strategy must be full, anchored or recent")
        options = {}
        if strategy != "full":
            options["count"] = settings.get("count", 25 if strategy == "anchored" else 20)
        if strategy == "anchored":
            options["retain_latest"] = True
        spec = {"factory": SELECTORS[strategy], "settings": options}
    if not isinstance(spec, dict) or set(spec) - {"factory", "settings"}:
        raise ValueError("Memory selector requires factory and optional settings")
    if not isinstance(spec.get("factory"), str) or not isinstance(spec.get("settings", {}), dict):
        raise ValueError("Memory selector requires a factory path and settings object")
    return {**spec, "factory": canonical_factory_path(spec["factory"])}


def build_selector(settings):
    spec = selector_spec(settings)
    selector = load_factory(spec["factory"])(**spec.get("settings", {}))
    if any(not callable(getattr(selector, name, None)) for name in ("configure", "build")):
        raise ValueError("Memory selector must implement configure() and build()")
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
