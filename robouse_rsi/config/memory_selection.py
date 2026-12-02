"""Resolve a memory selector; old strategy names remain configuration aliases."""

from inspect import signature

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


def validate_selector(settings, *, protocol="memory", full_history=False):
    """Check factory arguments without creating a selector or loading its state."""
    spec = selector_spec(settings)
    factory = load_factory(spec["factory"])
    try:
        parameters = signature(factory)
    except (TypeError, ValueError):
        # Some extension callables only expose their signature when invoked.
        parameters = None
    if parameters is not None:
        arguments = parameters.bind(**spec.get("settings", {}))
        arguments.apply_defaults()
        # Built-in selectors expose their option checks without opening an episode.
        if spec["factory"] == SELECTORS["recent"]:
            factory.validate_count(**arguments.arguments)
        elif spec["factory"] == SELECTORS["anchored"]:
            factory.validate_options(**arguments.arguments)
            factory.validate_maximum(settings.get("maximum"))
    if spec["factory"] == SELECTORS["full"]:
        maximum = settings.get("maximum")
        if maximum is not None and (type(maximum) is not int or maximum < 1):
            raise ValueError("maximum must be a positive integer or None")
    if spec["factory"] in SELECTORS.values():
        if protocol == "trajectory" and not callable(getattr(factory, "schedule", None)):
            raise ValueError("Trajectory selector must implement schedule()")
        if protocol == "indices" and not callable(getattr(factory, "select_indices", None)):
            raise ValueError("Conversation selector must implement select_indices(records)")
    if full_history and isinstance(factory, type):
        from robouse_rsi.context.selection.trajectory import FullTrajectoryView

        if not issubclass(factory, FullTrajectoryView):
            raise ValueError("Control context compaction requires full memory input")
    return spec
