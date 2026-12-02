"""Small checks shared by typed subsystem extension points."""

from robouse_rsi.utils.plugins import load_factory


def validate_extension(spec):
    if not isinstance(spec, dict) or set(spec) - {"factory", "settings"}:
        raise ValueError("Extension requires factory and optional settings")
    if not isinstance(spec.get("factory"), str) or not isinstance(spec.get("settings", {}), dict):
        raise ValueError("Extension requires a factory path and a settings mapping")
    return load_factory(spec["factory"])


def build_extension(spec, *, requires, **dependencies):
    factory = validate_extension(spec)
    settings = spec.get("settings", {})
    if settings.keys() & dependencies.keys():
        raise ValueError("Extension settings cannot replace injected dependencies")
    instance = factory(**dependencies, **settings)
    missing = [name for name in requires if not callable(getattr(instance, name, None))]
    if missing:
        raise TypeError(f"Extension must implement {', '.join(missing)}")
    return instance
