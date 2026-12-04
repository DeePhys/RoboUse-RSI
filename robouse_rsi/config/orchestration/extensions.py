from robouse_rsi.utils.plugins import load_factory


def validate_extension(spec):
    if not isinstance(spec, dict) or set(spec) - {"factory", "settings"}:
        raise ValueError("Extension requires factory and optional settings")
    if not isinstance(spec.get("factory"), str) or not isinstance(spec.get("settings", {}), dict):
        raise ValueError("Extension requires a factory path and a settings mapping")
    return load_factory(spec["factory"])
